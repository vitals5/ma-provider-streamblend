"""Signal-level and scheduling checks independent of hardware."""

import asyncio
import time
from contextlib import aclosing
from types import SimpleNamespace

import numpy as np
import pytest

from streamblend import mixer as mixer_module
from streamblend.constants import FRAME_BYTES, FRAME_SAMPLES, SAMPLE_RATE, SILENCE
from streamblend.mixer import AutoDucker, Ducking, MixerEngine, OutputBuffer


async def test_two_sines() -> None:
    """Compare every sample of both stereo channels with the mathematical sum."""
    mixer = MixerEngine(2, Ducking(enabled=False))
    t = np.arange(FRAME_SAMPLES) / SAMPLE_RATE
    waves = [np.rint(8000 * np.sin(2 * np.pi * freq * t)).astype("<i2") for freq in (440, 880)]
    for channel, wave in zip(mixer.channels, waves, strict=True):
        await channel.buffer.put(np.repeat(wave, 2).tobytes())
    actual = np.frombuffer(mixer.mix_frame(), dtype="<i2")
    np.testing.assert_array_equal(actual, np.repeat(waves[0] + waves[1], 2))


async def test_silence_gain_and_mute() -> None:
    """Underruns freeze position, while mute suppresses output during playback."""
    mixer = MixerEngine(2)
    primary, background = mixer.channels
    primary.volume = 50
    stereo = np.tile(np.array([12000, -8000], dtype="<i2"), FRAME_SAMPLES)
    background.buffer.pause()
    await primary.buffer.put(stereo.tobytes())
    np.testing.assert_array_equal(np.frombuffer(mixer.mix_frame(), "<i2"), stereo // 4)
    assert primary.elapsed == 0.02
    assert mixer.mix_frame() == SILENCE
    assert primary.elapsed == 0.02
    assert background.elapsed == 0
    primary.muted = True
    await primary.buffer.put(stereo.tobytes())
    assert mixer.mix_frame() == bytes(3840)
    assert primary.elapsed == 0.04


@pytest.mark.parametrize("count", [2, 4])
async def test_peak_limiter(count: int) -> None:
    """Even coherent full-scale peaks keep their polarity and headroom."""
    mixer = MixerEngine(count, Ducking(enabled=False))
    stereo = np.tile(np.array([32767, -32768], dtype="<i2"), FRAME_SAMPLES)
    for channel in mixer.channels:
        await channel.buffer.put(stereo.tobytes())
    result = np.frombuffer(mixer.mix_frame(), dtype="<i2").reshape(-1, 2)
    assert np.all((result[:, 0] > 30900) & (result[:, 0] <= 30935))
    assert np.all((result[:, 1] < -30900) & (result[:, 1] >= -30935))


def test_ducking_timing() -> None:
    """A -10 dBFS trigger reaches the target at 50 ms, holds 400 ms and releases in 1 s."""
    ducker = AutoDucker(Ducking())
    voice = np.full((FRAME_SAMPLES, 2), 10 ** (-10 / 20), dtype=np.float32)
    floor = 10 ** (-12 / 20)
    assert ducker.envelope(voice * 0.01) == 1
    attack = np.concatenate([np.asarray(ducker.envelope(voice)).ravel() for _ in range(3)])
    assert np.all(np.diff(attack) <= 0)
    assert attack[2398] > floor
    assert attack[2399] == pytest.approx(floor)
    assert all(ducker.envelope(None) == pytest.approx(floor) for _ in range(20))
    release = np.concatenate([np.asarray(ducker.envelope(None)).ravel() for _ in range(50)])
    assert np.all(np.diff(release) >= 0)
    assert release[23999] == pytest.approx((1 + floor) / 2, abs=1e-5)
    assert release[-1] == pytest.approx(1, abs=1e-5)


async def test_background_sidechain() -> None:
    """Only channel one triggers and every background receives the same gain."""
    mixer = MixerEngine(4)
    # Separate the voice and the background by ear to isolate the contributions.
    frame = SILENCE
    for _ in range(4):
        for i, channel in enumerate(mixer.channels):
            await channel.buffer.put(
                np.tile(
                    np.array([15000, 0] if i == 0 else [0, 1000], dtype="<i2"), FRAME_SAMPLES
                ).tobytes()
            )
        frame = mixer.mix_frame()
    left, right = np.frombuffer(frame, "<i2")[-2:]
    assert left == 15000
    assert right == round(3000 * 10 ** (-12 / 20))


async def test_shared_clock_and_idle() -> None:
    """Two subscribers advance one clock, with no silent run-on after closing."""
    mixer = MixerEngine(2)
    primary = mixer.channels[0]
    for _ in range(15):
        await primary.buffer.put(SILENCE)
    start = time.monotonic()
    async with aclosing(mixer.stream()) as first, aclosing(mixer.stream()) as slow:
        await asyncio.gather(anext(first), anext(slow))
        for _ in range(6):
            assert len(await anext(first)) == FRAME_BYTES
        assert time.monotonic() - start >= 0.105
        assert primary.elapsed <= time.monotonic() - start + 0.025
        assert primary.elapsed >= 0.14
        await first.aclose()
        assert bool(mixer.listening)
        assert await anext(slow) == SILENCE
    assert not mixer.listening
    elapsed = primary.elapsed
    await asyncio.sleep(0.05)
    assert primary.elapsed == elapsed
    async with aclosing(mixer.stream()) as reopened:
        assert await anext(reopened) == SILENCE
        await mixer.close()
        with pytest.raises(StopAsyncIteration):
            await anext(reopened)


async def test_repeated_reconnect() -> None:
    """Reconnect repeatedly, including cancellation during a pending output request."""
    mixer = MixerEngine(2)
    for _ in range(50):
        async with aclosing(mixer.stream()) as listener:
            assert await anext(listener) == SILENCE
            waiting = asyncio.create_task(anext(listener))
            await asyncio.sleep(0)
            waiting.cancel()
            await asyncio.gather(waiting, return_exceptions=True)
        assert not mixer.listening
    assert all(task.get_name() != "streamblend-clock" for task in asyncio.all_tasks())


async def test_limiter_release_across_silence() -> None:
    """Recover without a step at the next frame and without attenuating a later item."""
    mixer = MixerEngine(2, Ducking(enabled=False))
    primary, background = mixer.channels
    for channel in (primary, background):
        await channel.buffer.put(b"\xff\x7f" * FRAME_SAMPLES * 2)
    mixer.mix_frame()
    quiet = np.full(FRAME_SAMPLES * 2, 10000, dtype="<i2").tobytes()
    await primary.buffer.put(quiet)
    ramp = np.frombuffer(mixer.mix_frame(), "<i2")[::2]
    assert 4700 < ramp[0] < 4750
    assert 5700 < ramp[-1] < 5750
    assert np.abs(np.diff(ramp)).max() <= 2
    for _ in range(10):
        assert mixer.mix_frame() == SILENCE
    await primary.buffer.put(quiet)
    assert mixer.mix_frame() == quiet


async def test_fade_and_slow_listener() -> None:
    """Attenuate the whole mix, count slow readers and flush their full backlog."""
    mixer = MixerEngine(2)
    tone = np.full(FRAME_SAMPLES * 2, 10000, dtype="<i2").tobytes()
    mixer.fade_seconds = 10
    mixer.fade_end = time.monotonic() + 5
    await mixer.channels[0].buffer.put(tone)
    assert np.frombuffer(mixer.mix_frame(), "<i2")[0] == pytest.approx(5000, abs=10)
    mixer.fade_end = time.monotonic() - 1
    await mixer.channels[0].buffer.put(tone)
    assert mixer.mix_frame() == SILENCE
    mixer.fade_end = None
    for _ in range(12):
        await mixer.channels[0].buffer.put(tone)
    async with aclosing(mixer.stream()) as stream:
        assert await anext(stream) == tone
        await asyncio.sleep(0.15)
        assert mixer.dropped_frames > 0
        mixer.channels[0].buffer.flush()
        mixer.flush_output()
        assert await anext(stream) == SILENCE


@pytest.mark.parametrize(
    ("buffered", "stall", "phases", "resets"),
    [
        (True, 0.114, (10,), 0),
        (True, 0.134, (10, 14), 0),
        (False, 0.114, (10,), 12),
        (True, 1.0, (10,), 12),
    ],
)
async def test_mixer_scheduling_delays(
    monkeypatch: pytest.MonkeyPatch,
    *,
    buffered: bool,
    stall: float,
    phases: tuple[int, ...],
    resets: int,
) -> None:
    """Keep ordered PCM and the book position through single and clustered stalls."""
    mixer = MixerEngine(2)
    output = OutputBuffer(buffered=buffered)
    now = 0.0
    ticks = 0
    primary = mixer.channels[0]
    wakeups: list[tuple[float, float]] = []

    async def delayed_sleep(delay: float) -> None:
        nonlocal ticks, now
        ticks += 1
        wakeups.append((now, primary.elapsed))
        await asyncio.sleep(0)
        now += delay + (stall if ticks % 50 in phases and primary.elapsed < 11.5 else 0)

    monkeypatch.setattr(mixer_module, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(
        mixer_module,
        "asyncio",
        SimpleNamespace(
            sleep=delayed_sleep, create_task=asyncio.create_task, gather=asyncio.gather
        ),
    )
    frames = [n.to_bytes(2, "little") * (FRAME_BYTES // 2) for n in range(1, 602)]
    for frame in frames[:15]:
        await primary.buffer.put(frame)
    async with asyncio.timeout(3), aclosing(mixer.stream(output)) as stream:
        for index, frame in enumerate(frames):
            assert await anext(stream) == frame
            if index + 15 < len(frames):
                await primary.buffer.put(frames[index + 15])
        assert mixer.clock_resets == resets
        assert now == pytest.approx(12 + resets * stall)
        assert not output.dropped
        assert not primary.underruns
    previous = 0.0
    for wall_time, elapsed in wakeups:
        assert 0 < elapsed - previous <= 0.08001
        assert elapsed <= wall_time + 0.02001
        previous = elapsed


async def test_input_underrun_reporting() -> None:
    """Ignore startup, pause and stop when counting missing input frames."""
    mixer = MixerEngine(2)
    primary = mixer.channels[0]
    mixer.mix_frame()
    await primary.buffer.put(SILENCE)
    mixer.mix_frame()
    mixer.mix_frame()
    primary.buffer.pause()
    mixer.mix_frame()
    primary.buffer.flush()
    mixer.mix_frame()
    assert primary.underruns == 1
    assert mixer.channels[1].underruns == 0
