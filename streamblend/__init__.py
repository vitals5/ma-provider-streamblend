"""StreamBlend community player provider with a shared live audio source."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import aclosing
from typing import TYPE_CHECKING

import numpy as np
from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType, MediaType, PlaybackState, ProviderFeature
from music_assistant_models.errors import MediaNotFoundError

from music_assistant.models.media_capabilities import AudioSourceMixin
from music_assistant.models.player_provider import PlayerProvider

from .constants import FRAME_MS, OUTPUT_ID, RAOP_PREROLL_MS, SILENCE
from .mixer import AutoDucker, Ducking, MixerEngine, OutputBuffer
from .player import VirtualInputPlayer
from .source import mix_output_source, stream_details

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.media_items import AudioSource
    from music_assistant_models.provider import ProviderManifest
    from music_assistant_models.streamdetails import StreamDetails

    from music_assistant.helpers.json import SerializableType
    from music_assistant.mass import MusicAssistant

SUPPORTED_FEATURES = {ProviderFeature.AUDIO_SOURCE}
DEFAULTS = Ducking()
SIGNAL_THRESHOLD = 33  # -60 dBFS in signed 16-bit PCM
PRESETS = {
    "book": (100, 40, -12.0),
    "nature": (100, 50, -6.0),
    "podcast": (100, 35, -18.0),
    "free": (80, 80, 0.0),
    "sleep": (80, 30, -8.0),
}


def _toggle(key: str, *, default: bool, advanced: bool = False) -> ConfigEntry:
    """Define a localized switch."""
    return ConfigEntry(
        key=key, type=ConfigEntryType.BOOLEAN, default_value=default, advanced=advanced
    )


def _number(key: str, default: float, limits: tuple[int, int]) -> ConfigEntry:
    """Enforce the slider range for API clients as well as the UI."""
    low, high = limits
    return ConfigEntry(
        key=key,
        type=ConfigEntryType.INTEGER if isinstance(default, int) else ConfigEntryType.FLOAT,
        default_value=default,
        range=limits,
        advanced=key.startswith("ducking_") or key == "fade_seconds",
        requires_reload=key == "channel_count",
        validate=lambda value: isinstance(value, int | float) and low <= value <= high,
        depends_on="ducking_enabled" if key.startswith("ducking_") else None,
    )


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> StreamBlendProvider:
    """Create one mixer for this MA server."""
    return StreamBlendProvider(mass, manifest, config, SUPPORTED_FEATURES)


class StreamBlendProvider(AudioSourceMixin, PlayerProvider):
    """Provide virtual queue destinations and the live mix through one instance."""

    inputs: list[VirtualInputPlayer]
    output: AudioSource

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Offer visible MA players, excluding all inputs and their groups."""
        choices = [ConfigValueOption("manual")]
        choices.extend(
            ConfigValueOption(player.player_id, player.name)
            for player in self.mass.players.all_players()
            if player.provider_id != self.instance_id
            and not self._feedback({player.player_id, *player.group_members})
        )
        return (
            _number("channel_count", 2, (2, 4)),
            ConfigEntry(
                key="channel_names",
                type=ConfigEntryType.STRING,
                required=False,
                default_value="",
                requires_reload=True,
            ),
            ConfigEntry(
                key="preset",
                type=ConfigEntryType.STRING,
                default_value="custom",
                options=[ConfigValueOption(key) for key in ("custom", *PRESETS)],
            ),
            ConfigEntry(
                key="target_player",
                type=ConfigEntryType.STRING,
                default_value="manual",
                options=choices,
            ),
            _toggle("auto_start_inputs", default=True),
            _toggle("allow_takeover", default=False, advanced=True),
            _toggle("raop_preroll", default=True, advanced=True),
            _toggle("ducking_enabled", default=DEFAULTS.enabled),
            _toggle("pause_inputs_on_disconnect", default=True),
            _toggle("link_pause", default=False),
            _toggle("stop_background", default=False),
            _number("sleep_minutes", 0, (0, 480)),
            _number("fade_seconds", 15, (0, 120)),
            _number("ducking_threshold_db", DEFAULTS.threshold_db, (-90, 0)),
            _number("ducking_reduction_db", DEFAULTS.reduction_db, (-60, 0)),
            _number("ducking_attack_ms", DEFAULTS.attack_ms, (1, 2000)),
            _number("ducking_hold_ms", DEFAULTS.hold_ms, (0, 5000)),
            _number("ducking_release_ms", DEFAULTS.release_ms, (1, 10000)),
        )

    def _ducking(self) -> Ducking:
        """Read the current sidechain settings."""
        return Ducking(
            enabled=self.get_config_value("ducking_enabled", DEFAULTS.enabled),
            threshold_db=self.get_config_value("ducking_threshold_db", DEFAULTS.threshold_db),
            reduction_db=self.get_config_value("ducking_reduction_db", DEFAULTS.reduction_db),
            attack_ms=self.get_config_value("ducking_attack_ms", DEFAULTS.attack_ms),
            hold_ms=self.get_config_value("ducking_hold_ms", DEFAULTS.hold_ms),
            release_ms=self.get_config_value("ducking_release_ms", DEFAULTS.release_ms),
        )

    def saved_levels(self, index: int) -> tuple[int, bool]:
        """Restore the local level and mute flag without persisting any media."""
        volume = self.get_setup_value(f"volume_{index}", 100)
        return (
            volume if isinstance(volume, int) and 0 <= volume <= 100 else 100,
            self.get_setup_value(f"mute_{index}", default=False) is True,
        )

    def save_levels(self, player: VirtualInputPlayer) -> None:
        """Use MA's debounced configuration store."""
        self._update_setup_data(f"volume_{player.index}", player.channel.volume, immediate=False)
        self._update_setup_data(f"mute_{player.index}", player.channel.muted, immediate=False)

    async def _apply_preset(self, changed_keys: set[str]) -> None:
        """Apply starting levels only when switching to another preset."""
        preset = self.get_config_value("preset", "custom")
        if "values/preset" in changed_keys and preset in PRESETS:
            voice, music, reduction = PRESETS[preset]
            self._update_config_value("ducking_enabled", reduction != 0)
            self._update_config_value("ducking_reduction_db", reduction)
            for index in range(self.get_config_value("channel_count", 2)):
                volume = music if index else voice
                if index < len(self.inputs):
                    await self.inputs[index].volume_set(volume)
                else:
                    self._update_setup_data(f"volume_{index}", volume, immediate=False)

    async def update_config(self, config: ProviderConfig, changed_keys: set[str]) -> None:
        """Apply live settings in place. Only rebuild players for topology changes."""
        rebuild = {"values/channel_count", "values/channel_names"}
        await super().update_config(config, changed_keys & (rebuild | {"name", "values/log_level"}))
        await self._apply_preset(changed_keys)
        if self.mixer.ducker.settings != (settings := self._ducking()):
            self.mixer.ducker = AutoDucker(settings)
        self._pause_on_disconnect = self.get_config_value(
            "pause_inputs_on_disconnect", default=True
        )
        if not self.get_config_value("link_pause", default=False) and self.mixer.listening:
            for channel in self.inputs[1:]:
                channel.follow_primary(paused=False)
        if not self.get_config_value("auto_start_inputs", default=True):
            self._cancel_input_starts()
        if "values/sleep_minutes" in changed_keys:
            self._cancel_sleep()
            if any(channel.playback_state == PlaybackState.PLAYING for channel in self.inputs):
                self._arm_sleep()
        if self.mixer.fade_end is not None:
            self.mixer.fade_seconds = min(
                self.get_config_value("fade_seconds", 15),
                self.get_config_value("sleep_minutes", 0) * 60,
            )

    async def handle_async_init(self) -> None:
        """Configure the shared engine before discovery and source enumeration."""
        self._seen_selections: set[str] = set()
        self._input_starts: set[asyncio.Task[None]] = set()
        self._timer: asyncio.TimerHandle | None = None
        self._end_check: asyncio.TimerHandle | None = None
        self._opening: asyncio.Task[None] | None = None
        self._expiring: asyncio.Task[None] | None = None
        self.mixer = MixerEngine(self.get_config_value("channel_count", 2), self._ducking())
        self.mixer.on_listening = self._listening_changed
        self._pause_on_disconnect = self.get_config_value(
            "pause_inputs_on_disconnect", default=True
        )
        self.output = mix_output_source(self.domain, self.instance_id)
        names = (self.get_config_value("channel_names", "") or "").split(",")
        names.extend([""] * len(self.mixer.channels))
        self.inputs = [
            VirtualInputPlayer(
                self,
                i,
                names[i].strip()
                or f"StreamBlend Ch {i + 1} ({'Primary' if i == 0 else 'Background'})",
            )
            for i in range(len(self.mixer.channels))
        ]

    def _feedback(self, targets: set[str]) -> bool:
        """Check protocol IDs and MA player IDs, including linked members."""
        return any(
            p.protocol_id in targets or (p.player is not None and p.player.player_id in targets)
            for p in getattr(self, "inputs", ())
        )

    def request_output(self) -> None:
        """Schedule one route request outside the input command's player lock."""
        if self.get_config_value("target_player", "manual") == "manual":
            return
        if self._opening is None or self._opening.done():
            self._opening = asyncio.create_task(self._open_target())

    async def _open_target(self) -> None:
        """Keep busy speakers, grouped members and inaccessible destinations safe."""
        target = self.get_config_value("target_player", "manual")
        if self.mixer.listening or not any(p.waiting for p in self.inputs):
            return
        player = next(
            (
                p
                for p in self.mass.players.all_players(return_unavailable=False)
                if p.player_id == target
            ),
            None,
        )
        if (
            player is None
            or player.active_group
            or player.synced_to
            or self._feedback({target, *player.group_members})
        ):
            self.logger.warning(
                "StreamBlend target unavailable, grouped or invalid. Select the mix manually."
            )
            return
        source = self.mass.players.get_player_audio_source(target)
        if source and source[1] is self and player.playback_state == PlaybackState.PLAYING:
            return
        if not self.get_config_value("allow_takeover", default=False) and (
            player.playback_state != PlaybackState.IDLE or source is not None
        ):
            self.logger.debug("StreamBlend left the busy target unchanged")
            return
        try:
            await self.mass.players.select_source(target, self.output.uri)
        except Exception:
            self.logger.exception("StreamBlend could not start the configured target")

    def input_started(self, player: VirtualInputPlayer) -> None:
        """Start the shared timer once and release any linked background pauses."""
        if player.index == 0:
            if self._end_check:
                self._end_check.cancel()
                self._end_check = None
            for other in self.inputs[1:]:
                other.follow_primary(paused=False)
        self._arm_sleep()

    def primary_paused(self) -> None:
        """Follow an explicit primary pause without changing a manually paused channel."""
        if self.get_config_value("link_pause", default=False):
            for other in self.inputs[1:]:
                other.follow_primary(paused=True)

    def primary_finished(self) -> None:
        """Allow MA to advance tracks before applying the end-of-queue option."""
        if self.get_config_value("stop_background", default=False):
            if self._end_check:
                self._end_check.cancel()
            self._end_check = self.mass.call_later(3, self._stop_background)

    async def _stop_background(self) -> None:
        """Stop the remaining inputs only after the final primary item drains."""
        self._end_check = None
        primary = self.inputs[0]
        if not self.get_config_value("stop_background", default=False) or not primary.player:
            return
        queue = self.mass.player_queues.get(primary.player.player_id)
        if queue and queue.next_item is not None:
            return
        for other in self.inputs[1:]:
            if primary.playback_state != PlaybackState.IDLE:
                return
            if other.playback_state != PlaybackState.IDLE:
                await other.stop()

    def _arm_sleep(self) -> None:
        """Measure wall time from the first input with a connected output."""
        minutes = self.get_config_value("sleep_minutes", 0)
        if not minutes or self._timer or self._expiring:
            return
        self.mixer.fade_end = time.monotonic() + minutes * 60
        self.mixer.fade_seconds = min(self.get_config_value("fade_seconds", 15), minutes * 60)
        self._timer = asyncio.get_running_loop().call_later(minutes * 60, self._sleep_due)

    def _cancel_sleep(self) -> None:
        """Disarm on a full listener disconnect, unload or timer change."""
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.mixer.fade_end = None

    def _sleep_due(self) -> None:
        """Pause all queues before returning control to the speakers."""
        self._expiring = asyncio.create_task(self.sleep_now())

    async def sleep_now(self) -> None:
        """Release only sessions that still belong to this exact mix."""
        try:
            self._cancel_input_starts()
            for channel in self.inputs:
                await channel.pause()
            self._cancel_sleep()
            for player in list(self.mass.players.iter_players()):
                session = self.mass.players.audio_sources.get(player.player_id)
                if (
                    session
                    and session.provider_instance_id == self.instance_id
                    and session.source_id == OUTPUT_ID
                ):
                    try:
                        await self.mass.players.deselect_source(
                            player.player_id,
                            provider_instance_id=self.instance_id,
                            source_id=OUTPUT_ID,
                            playback_session_id=session.playback_session_id,
                        )
                    except Exception:
                        self.logger.exception("Could not release a StreamBlend output after sleep")
        finally:
            self._expiring = None

    def _start_mix_inputs(self, details: StreamDetails, *, first_listener: bool) -> None:
        """Treat a new MA selection as play, but leave transport reconnects alone."""
        sessions = self.mass.players.audio_sources
        self._seen_selections.intersection_update(s.playback_session_id for s in sessions)
        for session in sessions:
            if (
                session.provider_instance_id != self.instance_id
                or session.streamdetails is not details
            ):
                continue
            if session.playback_session_id in self._seen_selections:
                return
            self._seen_selections.add(session.playback_session_id)
            break
        if (
            not first_listener
            or self._expiring
            or not self.get_config_value("auto_start_inputs", default=True)
        ):
            return
        for channel in self.inputs:
            if channel.playback_state == PlaybackState.PLAYING:
                continue
            task = asyncio.create_task(self._play_input_queue(channel))
            self._input_starts.add(task)
            task.add_done_callback(self._input_starts.discard)

    async def _play_input_queue(self, channel: VirtualInputPlayer) -> None:
        """Resume independently so a slow input cannot block the output or other queues."""
        try:
            player = channel.player
            if (
                not self.mixer.listening
                or player is None
                or not player.available
                or player.active_group
                or player.synced_to
                or channel.playback_state == PlaybackState.PLAYING
                or self.mass.players.get_player_audio_source(player.player_id)
            ):
                return
            queue = self.mass.player_queues.get(player.player_id)
            if not queue or not queue.items or queue.ended:
                return
            # A disconnect pauses the protocol immediately. Its queue may still
            # report PLAYING until MA processes the player update.
            if channel.playback_state == PlaybackState.PAUSED:
                await self.mass.players.cmd_play(player.player_id)
            elif queue.state != PlaybackState.PLAYING:
                await self.mass.player_queues.play(queue.queue_id)
        except Exception:
            self.logger.exception("StreamBlend could not start channel %d", channel.index + 1)

    def _cancel_input_starts(self) -> None:
        """Prevent delayed queue commands from restarting a stopped mix."""
        for task in self._input_starts:
            task.cancel()

    def _listening_changed(self) -> None:
        """Handle the first listener arriving or the last leaving."""
        if not self.mixer.listening:
            self._cancel_input_starts()
            self._cancel_sleep()
        for player in self.inputs:
            player.listening_changed(
                connected=self.mixer.listening, pause_on_disconnect=self._pause_on_disconnect
            )

    async def discover_players(self) -> None:
        """Register each channel once even when discovery runs again."""
        for player in self.inputs:
            if self.get_protocol(player.protocol_id) is None:
                await self.mass.players.register(player)

    async def get_diagnostics(self) -> dict[str, SerializableType]:
        """Report transport health without names, network addresses or media identifiers."""
        return {
            "listening": self.mixer.listening,
            "dropped_output_frames": self.mixer.dropped_frames,
            "clock_resets": self.mixer.clock_resets,
            "sleep_timer_active": self._timer is not None,
            "inputs": [
                {
                    "state": p.playback_state.value,
                    "waiting": p.waiting,
                    "volume": p.channel.volume,
                    "muted": p.channel.muted,
                    "consumed_seconds": round(p.channel.elapsed, 2),
                }
                for p in self.inputs
            ],
        }

    async def get_audio_sources(self) -> list[AudioSource]:
        """Expose exactly one live mix."""
        return [self.output]

    async def on_source_selected(
        self, source_id: str, player_id: str, owner_player_id: str, stream_session_id: str
    ) -> None:
        """Reject feedback also when a group or stream route initiated playback."""
        targets = {player_id, owner_player_id}
        if owner := self.mass.players.get_player(owner_player_id):
            targets.update(owner.group_members)
        if self._feedback(targets):
            raise RuntimeError("StreamBlend Mix Output cannot play on a StreamBlend input")

    async def get_stream_details(self, item_id: str, media_type: MediaType) -> StreamDetails:
        """Advertise a continuous, non-seekable PCM stream."""
        return stream_details(self.instance_id, item_id, media_type)

    def _is_raop(self, details: StreamDetails) -> bool:
        """Match this particular MA request to its active AirPlay 1 receiver."""
        for session in self.mass.players.audio_sources:
            if (
                session.provider_instance_id != self.instance_id
                or session.streamdetails is not details
            ):
                continue
            player = self.mass.players.get_player(session.player_id)
            output = player.resolve_output_protocol() if player else None
            if output is None or output.provider.domain != "airplay":
                return False
            # MA's AirPlay provider exposes StreamingProtocol as an IntEnum.
            # Do not import its optional dependencies or guess on unknown routes.
            return getattr(getattr(output, "protocol", None), "name", None) == "RAOP"
        return False

    def _log_output_peak(self, peak: int, previous: str | None) -> str:
        """Log changes between signal and near silence without including media identifiers."""
        state = "signal" if peak >= SIGNAL_THRESHOLD else "near silence"
        if state != previous:
            self.logger.debug(
                "StreamBlend Mix Output %s (5s peak %d/32768) | %s",
                state,
                peak,
                " | ".join(
                    f"Ch {i} {player.playback_state.value} "
                    f"vol={channel.volume} muted={channel.muted} "
                    f"consumed={channel.elapsed:.1f}s"
                    for i, (player, channel) in enumerate(
                        zip(self.inputs, self.mixer.channels, strict=True), 1
                    )
                ),
            )
        return state

    async def get_audio_stream(
        self, streamdetails: StreamDetails, seek_position: int = 0
    ) -> AsyncGenerator[bytes]:
        """Attach each request to the shared clock until MA closes it."""
        if streamdetails.item_id != OUTPUT_ID:
            raise MediaNotFoundError(streamdetails.item_id)
        self.logger.debug("StreamBlend Mix Output opened")
        peak = 0
        previous = None
        signal_frames = 0
        raop = self._is_raop(streamdetails)
        output = OutputBuffer(buffered=raop and self.get_config_value("raop_preroll", default=True))
        resets = self.mixer.clock_resets
        underruns = [ch.underruns for ch in self.mixer.channels]
        started = time.monotonic()
        try:
            if output.buffered:
                # Prime the receiver without advancing the shared playback position.
                self.logger.info("StreamBlend AirPlay RAOP preroll %d ms", RAOP_PREROLL_MS)
                for _ in range(RAOP_PREROLL_MS // FRAME_MS):
                    yield SILENCE
            first_listener = not self.mixer.listening
            async with aclosing(self.mixer.stream(output)) as stream:
                count = 0
                first_frame = True
                async for frame in stream:
                    if first_frame:
                        first_frame = False
                        self._start_mix_inputs(streamdetails, first_listener=first_listener)
                    debug = self.logger.isEnabledFor(logging.DEBUG)
                    if raop or debug:
                        samples = np.frombuffer(frame, dtype="<i2")
                        frame_peak = max(int(samples.max()), -int(samples.min()))
                        signal_frames += int(frame_peak >= SIGNAL_THRESHOLD)
                        peak = max(peak, frame_peak)
                    if not debug:
                        yield frame
                        continue
                    count += 1
                    if count == 5000 // FRAME_MS:
                        previous = self._log_output_peak(peak, previous)
                        count = peak = 0
                    yield frame
        finally:
            if raop:
                self.logger.info(
                    "StreamBlend AirPlay RAOP closed | buffered=%s duration=%.2fs live=%.2fs "
                    "signal=%.2fs max_gap_ms=%.0f dropped=%d flushed=%d clock_resets=%d "
                    "input_empty_ms=%s",
                    output.buffered,
                    time.monotonic() - started,
                    output.delivered * FRAME_MS / 1000,
                    signal_frames * FRAME_MS / 1000,
                    output.max_gap * 1000,
                    output.dropped,
                    output.flushed,
                    self.mixer.clock_resets - resets,
                    [
                        (ch.underruns - start) * FRAME_MS
                        for ch, start in zip(self.mixer.channels, underruns, strict=True)
                    ],
                )
            self.logger.debug(
                "StreamBlend Mix Output closed | cumulative dropped frames=%d clock resets=%d",
                self.mixer.dropped_frames,
                self.mixer.clock_resets,
            )

    async def unload(self, is_removed: bool = False) -> None:  # noqa: FBT001, FBT002
        """MA has detached the protocols. End any remaining output requests."""
        self._cancel_sleep()
        if self._end_check:
            self._end_check.cancel()
        self._cancel_input_starts()
        await asyncio.gather(*self._input_starts, return_exceptions=True)
        for task in (self._opening, self._expiring):
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        await self.mixer.close()
