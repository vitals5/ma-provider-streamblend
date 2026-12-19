"""Virtual Music Assistant output protocol for one mixer input."""

from __future__ import annotations

import asyncio
import time
from contextlib import aclosing
from typing import TYPE_CHECKING

from music_assistant_models.enums import MediaType, PlaybackState, PlayerFeature, ProtocolRole
from music_assistant_models.errors import PlayerCommandFailed
from music_assistant_models.player import DeviceInfo

from music_assistant.constants import PlaybackMethod
from music_assistant.models.player_protocol import PlayerProtocol

from .constants import FRAME_BYTES, OUTPUT_ID
from .mixer import RingBuffer
from .source import pcm_format

if TYPE_CHECKING:
    from music_assistant_models.player import PlayerMedia

    from . import StreamBlendProvider


class VirtualInputPlayer(PlayerProtocol):
    """Report transport and position independently for each MA queue."""

    # This protocol renders its own queue. MA treats VIRTUAL non-flow outputs
    # as groups awaiting a leader and cannot advance their queues.
    _attr_role = ProtocolRole.NATIVE
    _attr_paused_position_reliable = True

    def __init__(self, provider: StreamBlendProvider, index: int, name: str) -> None:
        """Attach a stable protocol ID to the corresponding mixer channel."""
        super().__init__(provider, f"{provider.instance_id}_ch_{index + 1}")
        self._attr_name = name
        self._attr_device_info = DeviceInfo(manufacturer="StreamBlend", model="Mixer input")
        self._attr_supported_features = {
            PlayerFeature.PLAY_MEDIA,
            PlayerFeature.PAUSE,
            PlayerFeature.VOLUME_SET,
            PlayerFeature.VOLUME_MUTE,
        }
        self.blend = provider
        self.index = index
        self._linked_pause = False
        self._mixer = provider.mixer
        self.channel = self._mixer.channels[index]
        self.channel.volume, self.channel.muted = provider.saved_levels(index)
        self._attr_volume_level = self.channel.volume
        self._attr_volume_muted = self.channel.muted
        self._output_uri = provider.output.uri
        self._reader: asyncio.Task[None] | None = None
        self._report: asyncio.TimerHandle | None = None
        self._waiting = False

    @property
    def playback_methods(self) -> set[PlaybackMethod]:
        """Let MA handle chapters, track boundaries and seeks with a new play_media."""
        return {PlaybackMethod.TRACK_BY_TRACK}

    @property
    def default_playback_method(self) -> PlaybackMethod:
        """Use one PCM stream per item."""
        return PlaybackMethod.TRACK_BY_TRACK

    @property
    def elapsed_time(self) -> float:
        """Return stream time. MA adds the seek offset and applies playback speed."""
        return self.channel.elapsed

    @property
    def elapsed_time_last_updated(self) -> float:
        """Timestamp the current sample counter when queried."""
        return time.time()

    async def volume_set(self, volume_level: int) -> None:
        """Set the independent channel volume."""
        self.channel.volume = self._attr_volume_level = max(0, min(100, volume_level))
        self.blend.save_levels(self)
        self.update_state()

    async def volume_mute(self, muted: bool) -> None:  # noqa: FBT001
        """Silence the channel without pausing its clock."""
        self.channel.muted = self._attr_volume_muted = muted
        if muted:
            self._mixer.flush_output()
        self.blend.save_levels(self)
        self.update_state()

    def _publish(self) -> None:
        """Periodically correct MA's extrapolated position even on underruns."""
        if self._report:
            self._report.cancel()
            self._report = None
        if self.playback_state == PlaybackState.PLAYING:
            self._report = asyncio.get_running_loop().call_later(0.5, self._publish)
        self.update_state()

    def listening_changed(self, *, connected: bool, pause_on_disconnect: bool) -> None:
        """Freeze when unattended. Only an armed input starts on connection."""
        if connected and self._waiting:
            self._start()
        elif not connected and self.playback_state == PlaybackState.PLAYING:
            self._pause(waiting=not pause_on_disconnect)

    @property
    def waiting(self) -> bool:
        """Return whether this input needs a listener."""
        return self._waiting

    def follow_primary(self, *, paused: bool) -> None:
        """Resume only a background that the primary itself paused."""
        if paused and self.playback_state == PlaybackState.PLAYING:
            self._pause(waiting=False)
            self._linked_pause = True
        elif not paused and self._linked_pause:
            self._start()

    def _start(self) -> None:
        """Wait for a listener before opening a decoder or advancing MA time."""
        if not (media := self._attr_current_media):
            return
        self._linked_pause = False
        if not self._mixer.listening:
            self._pause(waiting=True)
            self.blend.request_output()
            return
        self._waiting = False
        self.channel.buffer.resume()
        self._attr_playback_state = PlaybackState.PLAYING
        if self._reader is None:
            self._reader = asyncio.create_task(
                self._read(media, self.channel.buffer), name=self.protocol_id
            )
        self._publish()
        self.blend.input_started(self)

    def _pause(self, *, waiting: bool) -> None:
        """Silence the input synchronously, including any pending mixed output."""
        self._waiting = waiting
        self.channel.buffer.pause()
        self._mixer.flush_output()
        self._attr_playback_state = PlaybackState.PAUSED
        self._publish()

    async def play(self) -> None:
        """Continue the current stream at its next unread sample."""
        self._start()

    async def pause(self) -> None:
        """Freeze the current media position."""
        if self._attr_current_media:
            self._linked_pause = False
            self._pause(waiting=False)
            if self.index == 0:
                self.blend.primary_paused()

    async def play_media(self, media: PlayerMedia) -> None:
        """Reject feedback before disturbing playback, then replace the input."""
        # A universal group hands its members a new URI. Check its live session
        # as well, including when a channel joins an already playing group.
        # On MA 2.11 queues use their player's ID directly.
        owner = media.source_id
        if owner and hasattr(self.mass.player_queues, "player_id_for"):
            owner = self.mass.player_queues.player_id_for(owner)
        active = self.mass.players.get_player_audio_source(owner) if owner else None
        if (
            media.uri == self._output_uri
            or (media.media_type == MediaType.AUDIO_SOURCE and media.uri == OUTPUT_ID)
            or (active and active[0].uri == self._output_uri)
        ):
            raise PlayerCommandFailed("StreamBlend Mix Output cannot play on a StreamBlend input")
        if not await self._reset():
            # A stop, detach or newer seek arrived while the decoder was closing.
            return
        self._attr_current_media = media
        self._attr_active_source = media.source_id
        self._start()

    async def _read(self, media: PlayerMedia, buffer: RingBuffer) -> None:
        """Frame arbitrary MA chunks, waiting for the mixer both on full and at EOF."""
        finished = False
        try:
            stream = self.mass.streams.get_stream(media, pcm_format(), self.protocol_id)
            pending = b""
            async with aclosing(stream):
                async for chunk in stream:
                    data = pending + chunk
                    end = len(data) - len(data) % FRAME_BYTES
                    for offset in range(0, end, FRAME_BYTES):
                        await buffer.put(data[offset : offset + FRAME_BYTES])
                    pending = data[end:]
                    await buffer.wait_writable()
            if pending:
                await buffer.put(pending)
            await buffer.drained.wait()
            finished = True
        except Exception:
            self.logger.exception("StreamBlend input stream failed")
        finally:
            if self._reader is asyncio.current_task():
                self._reader = None
                buffer.flush()
                self._attr_playback_state = PlaybackState.IDLE
                self._attr_current_media = None
                self._attr_active_source = None
                self._waiting = False
                self._publish()
                if finished and self.index == 0:
                    self.blend.primary_finished()

    async def _reset(self) -> bool:
        """Isolate the old producer and report whether this command still owns the input."""
        if self._report:
            self._report.cancel()
            self._report = None
        self._linked_pause = False
        self._waiting = False
        self._attr_current_media = None
        self._attr_active_source = None
        self._attr_playback_state = PlaybackState.IDLE
        self.channel.buffer.flush()
        next_buffer = self.channel.buffer = RingBuffer()
        self.channel.consumed = 0
        self._mixer.flush_output()
        task, self._reader = self._reader, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return self.channel.buffer is next_buffer

    async def stop(self) -> None:
        """Release the active stream immediately."""
        if await self._reset():
            self.update_state()

    async def on_detach(self) -> None:
        """Cancel decoding and progress updates on detach or provider reload."""
        await self._reset()
        await super().on_detach()
