"""StreamBlend community player provider with a shared live audio source."""

from __future__ import annotations

from contextlib import aclosing
from typing import TYPE_CHECKING

import numpy as np
from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType, MediaType, ProviderFeature
from music_assistant_models.errors import MediaNotFoundError

from music_assistant.models.media_capabilities import AudioSourceMixin
from music_assistant.models.player_provider import PlayerProvider

from .constants import FRAME_MS, OUTPUT_ID
from .mixer import Ducking, MixerEngine
from .player import VirtualInputPlayer
from .source import mix_output_source, stream_details

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.media_items import AudioSource
    from music_assistant_models.provider import ProviderManifest
    from music_assistant_models.streamdetails import StreamDetails

    from music_assistant.mass import MusicAssistant

SUPPORTED_FEATURES = {ProviderFeature.AUDIO_SOURCE}
DEFAULTS = Ducking()


def _number(key: str, default: float, limits: tuple[int, int]) -> ConfigEntry:
    """Enforce the slider range for API clients as well as the UI."""
    low, high = limits
    return ConfigEntry(
        key=key,
        type=ConfigEntryType.INTEGER if isinstance(default, int) else ConfigEntryType.FLOAT,
        default_value=default,
        range=limits,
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

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Expose settings with localized labels in strings.json."""
        return (
            _number("channel_count", 2, (2, 4)),
            ConfigEntry(
                key="channel_names", type=ConfigEntryType.STRING, required=False, default_value=""
            ),
            ConfigEntry(
                key="ducking_enabled", type=ConfigEntryType.BOOLEAN, default_value=DEFAULTS.enabled
            ),
            _number("ducking_threshold_db", DEFAULTS.threshold_db, (-90, 0)),
            _number("ducking_reduction_db", DEFAULTS.reduction_db, (-60, 0)),
            _number("ducking_attack_ms", DEFAULTS.attack_ms, (1, 2000)),
            _number("ducking_hold_ms", DEFAULTS.hold_ms, (0, 5000)),
            _number("ducking_release_ms", DEFAULTS.release_ms, (1, 10000)),
            ConfigEntry(
                key="pause_inputs_on_disconnect", type=ConfigEntryType.BOOLEAN, default_value=True
            ),
        )

    async def handle_async_init(self) -> None:
        """Configure the shared engine before discovery and source enumeration."""
        settings = Ducking(
            enabled=self.get_config_value("ducking_enabled", DEFAULTS.enabled),
            threshold_db=self.get_config_value("ducking_threshold_db", DEFAULTS.threshold_db),
            reduction_db=self.get_config_value("ducking_reduction_db", DEFAULTS.reduction_db),
            attack_ms=self.get_config_value("ducking_attack_ms", DEFAULTS.attack_ms),
            hold_ms=self.get_config_value("ducking_hold_ms", DEFAULTS.hold_ms),
            release_ms=self.get_config_value("ducking_release_ms", DEFAULTS.release_ms),
        )
        self.mixer = MixerEngine(self.get_config_value("channel_count", 2), settings)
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

    def _listening_changed(self) -> None:
        """Handle the first listener arriving or the last leaving."""
        for player in self.inputs:
            player.listening_changed(
                connected=self.mixer.listening, pause_on_disconnect=self._pause_on_disconnect
            )

    async def discover_players(self) -> None:
        """Register each channel once even when discovery runs again."""
        for player in self.inputs:
            if self.get_protocol(player.protocol_id) is None:
                await self.mass.players.register(player)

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
        for channel in self.inputs:
            ids = {channel.protocol_id}
            if channel.player:
                ids.add(channel.player.player_id)
            if ids & targets:
                raise RuntimeError("StreamBlend Mix Output cannot play on a StreamBlend input")

    async def get_stream_details(self, item_id: str, media_type: MediaType) -> StreamDetails:
        """Advertise a continuous, non-seekable PCM stream."""
        return stream_details(self.instance_id, item_id, media_type)

    async def get_audio_stream(
        self, streamdetails: StreamDetails, seek_position: int = 0
    ) -> AsyncGenerator[bytes]:
        """Attach each request to the shared clock until MA closes it."""
        if streamdetails.item_id != OUTPUT_ID:
            raise MediaNotFoundError(streamdetails.item_id)
        self.logger.info("StreamBlend Mix Output opened")
        peak = 0
        previous = None
        try:
            async with aclosing(self.mixer.stream()) as stream:
                count = 0
                async for frame in stream:
                    samples = np.frombuffer(frame, dtype="<i2")
                    peak = max(peak, int(samples.max()), -int(samples.min()))
                    count += 1
                    if count == 5000 // FRAME_MS:
                        state = "signal" if peak >= 33 else "near silence"
                        if state != previous:
                            self.logger.info(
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
                            previous = state
                        count = peak = 0
                    yield frame
        finally:
            self.logger.info("StreamBlend Mix Output closed")

    async def unload(self, is_removed: bool = False) -> None:  # noqa: FBT001, FBT002
        """MA has detached the protocols. End any remaining output requests."""
        await self.mixer.close()
