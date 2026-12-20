"""A single real-time PCM clock shared by all StreamBlend listeners."""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from .constants import (
    CHANNELS,
    FRAME_BYTES,
    FRAME_MS,
    FRAME_SAMPLES,
    MAX_RECOVERY_SECONDS,
    RAOP_PREROLL_MS,
    SAMPLE_BYTES,
    SAMPLE_RATE,
    SILENCE,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from numpy.typing import NDArray


class RingBuffer:
    """Bounded single-producer FIFO with a nonblocking audio-side read."""

    def __init__(self, capacity: int = 15) -> None:
        """Reserve up to 300 ms by default."""
        if capacity < 1:
            raise ValueError("Buffer capacity must be positive")
        self._capacity = capacity
        self._started = False
        self._frames: deque[bytes] = deque()
        self._resume: tuple[bytes, ...] | None = None
        self._writable = asyncio.Event()
        self._writable.set()
        self.drained = asyncio.Event()
        self.drained.set()

    async def put(self, frame: bytes) -> None:
        """Wait for space and accept a frame or a short final frame."""
        if not 0 < len(frame) <= FRAME_BYTES or len(frame) % SAMPLE_BYTES:
            raise ValueError("Invalid stereo PCM frame")
        await self.wait_writable()
        self.drained.clear()
        self._frames.append(frame)

    async def wait_writable(self) -> None:
        """Apply backpressure before pulling another decoder chunk."""
        while self._resume is not None or len(self._frames) == self._capacity:
            self._writable.clear()
            await self._writable.wait()

    def pop(self) -> bytes | None:
        """Return immediately even on underrun."""
        if not self._frames:
            return None
        self._started = True
        frame = self._frames.popleft()
        self._writable.set()
        if not self._frames:
            self.drained.set()
        return frame

    @property
    def waiting_for_data(self) -> bool:
        """Count starvation only after playback starts and outside a pause."""
        return self._started and self._resume is None and not self._frames

    def pause(self) -> None:
        """Empty the live FIFO, preserving unread samples for this decoder only."""
        if self._resume is None:
            self._resume = tuple(self._frames)
            self._frames.clear()

    def resume(self) -> None:
        """Resume this exact stream without skipping the decoder's read-ahead."""
        if self._resume is not None:
            self._frames.extend(self._resume)
            self._resume = None
            self._writable.set()

    def flush(self) -> None:
        """Discard all audio including any paused position."""
        self._resume = None
        self._started = False
        self._frames.clear()
        self._writable.set()
        self.drained.set()


@dataclass(slots=True)
class Channel:
    """One input and its media clock, counted in stereo sample pairs."""

    buffer: RingBuffer = field(default_factory=RingBuffer)
    volume: int = 100
    muted: bool = False
    consumed: int = 0
    underruns: int = 0

    @property
    def elapsed(self) -> float:
        """Return playback time relative to the most recent MA stream start."""
        return self.consumed / SAMPLE_RATE

    def read(self) -> NDArray[np.float32] | None:
        """Convert to normalized float stereo and apply perceptual gain."""
        if (frame := self.buffer.pop()) is None:
            if self.buffer.waiting_for_data:
                self.underruns += 1
            return None
        self.consumed += len(frame) // SAMPLE_BYTES
        if self.muted or self.volume == 0:
            return None
        samples = np.frombuffer(frame.ljust(FRAME_BYTES, b"\0"), dtype="<i2")
        return samples.astype(np.float32).reshape(-1, CHANNELS) * ((self.volume / 100) ** 2 / 32768)


@dataclass(frozen=True, slots=True)
class Ducking:
    """User settings for primary-channel sidechain compression."""

    enabled: bool = True
    threshold_db: float = -35.0
    reduction_db: float = -12.0
    attack_ms: int = 50
    hold_ms: int = 400
    release_ms: int = 1000


class AutoDucker:
    """Stereo-linked RMS detector and sample-interpolated gain envelope."""

    def __init__(self, settings: Ducking) -> None:
        """Precompute the reduction and time base."""
        self.settings = settings
        self._floor = float(np.float32(10 ** (settings.reduction_db / 20)))
        self._times = np.arange(1, FRAME_SAMPLES + 1, dtype=np.float32) * (1000 / SAMPLE_RATE)
        self._hold = 0
        self.gain = 1.0

    def envelope(self, primary: NDArray[np.float32] | None) -> float | NDArray[np.float32]:
        """Compute the gain for each stereo pair, holding across gaps in speech."""
        if not self.settings.enabled:
            return 1.0
        power = float(np.mean(primary * primary)) if primary is not None else 0.0
        level = 10 * math.log10(power) if power else -math.inf
        if level >= self.settings.threshold_db:
            self._hold = self.settings.hold_ms
            if self.gain <= self._floor:
                return self._floor
            ramp = self.gain - self._times * ((1 - self._floor) / self.settings.attack_ms)
            np.maximum(ramp, self._floor, out=ramp)
        else:
            delay = self._hold
            self._hold = max(0, delay - FRAME_MS)
            if delay >= FRAME_MS or self.gain >= 1:
                return self.gain
            ramp = np.maximum(0, self._times - delay) * (
                (1 - self._floor) / self.settings.release_ms
            )
            np.minimum(self.gain + ramp, 1, out=ramp)
        self.gain = float(ramp[-1])
        return ramp[:, None]


class PeakLimiter:
    """Fast stereo peak limiter with a -0.5 dBFS ceiling and gentle recovery."""

    def __init__(self) -> None:
        """Start at unity gain."""
        self._gain = 1.0
        self._release_step = FRAME_MS / 200
        self._ramp = np.arange(1, FRAME_SAMPLES + 1, dtype=np.float32)[:, None] / FRAME_SAMPLES

    def encode(self, samples: NDArray[np.float32] | None) -> bytes:
        """Limit peaks immediately, then release smoothly even across silent gaps."""
        if samples is None:
            self._gain = min(1.0, self._gain + self._release_step)
            return SILENCE
        peak = float(np.max(np.abs(samples)))
        limit = min(1.0, 10 ** (-0.5 / 20) / peak) if peak else 1.0
        if limit > self._gain:
            target = min(limit, self._gain + self._release_step)
            samples *= 32768 * (self._gain + self._ramp * (target - self._gain))
            self._gain = target
        else:
            self._gain = limit
            samples *= 32768 * limit
        np.rint(samples, out=samples)
        return samples.astype("<i2").tobytes()


DEFAULT_OUTPUT_FRAMES = 4


class OutputBuffer(asyncio.Queue[bytes | None]):
    """Bound the backlog separately for each listener without delaying the first frame."""

    def __init__(self, *, buffered: bool = False) -> None:
        """Retain up to 400 ms for buffered receivers and 80 ms otherwise."""
        super().__init__(maxsize=RAOP_PREROLL_MS // FRAME_MS if buffered else DEFAULT_OUTPUT_FRAMES)
        self.buffered = buffered
        self.dropped = 0
        self.flushed = 0
        self.delivered = 0
        self.max_gap = 0.0


class MixerEngine:
    """Mix each input once per tick, independent of the number of listeners."""

    def __init__(self, count: int, ducking: Ducking | None = None) -> None:
        """Create inputs, without starting a timer or decoding any audio."""
        if not 2 <= count <= 4:
            raise ValueError("StreamBlend requires two to four channels")
        self.channels = [Channel() for _ in range(count)]
        self.ducker = AutoDucker(ducking or Ducking())
        self.limiter = PeakLimiter()
        self.on_listening: Callable[[], None] | None = None
        self._listeners: set[OutputBuffer] = set()
        self._clock: asyncio.Task[None] | None = None
        self._closed = False
        self.dropped_frames = 0
        self.clock_resets = 0
        self.fade_end: float | None = None
        self.fade_seconds = 0.0

    @property
    def listening(self) -> bool:
        """Return whether an output is connected."""
        return bool(self._listeners)

    def mix_frame(self) -> bytes:
        """Read at most one frame per input. Missing inputs contribute silence."""
        primary = self.channels[0].read()
        gain = self.ducker.envelope(primary)
        mixed = primary
        for channel in self.channels[1:]:
            if (background := channel.read()) is not None:
                background *= gain
                if mixed is None:
                    mixed = background
                else:
                    mixed += background
        if mixed is not None and self.fade_end is not None:
            remaining = self.fade_end - time.monotonic()
            if remaining <= 0:
                mixed = None
            elif remaining < self.fade_seconds:
                mixed *= remaining / self.fade_seconds
        return self.limiter.encode(mixed)

    def flush_output(self) -> None:
        """Remove any already mixed frame awaiting delivery after transport changes."""
        for queue in self._listeners:
            queue.flushed += queue.qsize()
            while not queue.empty():
                queue.get_nowait()

    def _deliver_frame(self) -> None:
        """Mix once for all listeners, dropping only a slow listener's oldest frame."""
        frame = self.mix_frame()
        for queue in self._listeners:
            if queue.full():
                queue.get_nowait()
                self.dropped_frames += 1
                queue.dropped += 1
            queue.put_nowait(frame)

    async def _run(self) -> None:
        """Deliver only frames due on the monotonic timeline, even after a late wake-up."""
        period = FRAME_MS / 1000
        deadline = time.monotonic()
        while self._listeners:
            now = time.monotonic()
            late = now - deadline
            due = 1
            if late >= period:
                if late <= MAX_RECOVERY_SECONDS and any(q.buffered for q in self._listeners):
                    # An extra timer per overdue frame compounds closely spaced delays.
                    # Yield to readers and decoders after at most one standard output FIFO.
                    due = min(1 + int(late / period), DEFAULT_OUTPUT_FRAMES)
                elif late >= 2 * period:
                    self.clock_resets += 1
                    deadline = now
            for _ in range(due):
                self._deliver_frame()
            deadline += due * period
            await asyncio.sleep(max(0.0, deadline - time.monotonic()))

    async def stream(self, output: OutputBuffer | None = None) -> AsyncGenerator[bytes]:
        """Join at the live edge. A slow consumer cannot hold up another player."""
        if self._closed:
            return
        queue = output if output is not None else OutputBuffer()
        self._listeners.add(queue)
        try:
            if self._clock is None:
                if self.on_listening:
                    self.on_listening()
                self._clock = asyncio.create_task(self._run(), name="streamblend-clock")
            last = time.monotonic()
            while (frame := await queue.get()) is not None:
                now = time.monotonic()
                queue.max_gap = max(queue.max_gap, now - last)
                last = now
                queue.delivered += 1
                yield frame
        finally:
            self._listeners.discard(queue)
            if not self._listeners and self._clock is not None:
                if self.on_listening:
                    self.on_listening()
                await self._stop_clock()

    async def _stop_clock(self) -> None:
        """Detach before awaiting cancellation so a reconnect gets a fresh clock."""
        task, self._clock = self._clock, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def close(self) -> None:
        """Wake blocked consumers and release the clock on provider unload."""
        self._closed = True
        self.flush_output()
        for queue in self._listeners:
            queue.put_nowait(None)
        self._listeners.clear()
        await self._stop_clock()
