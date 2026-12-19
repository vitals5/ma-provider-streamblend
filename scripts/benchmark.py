"""Measure mixer pacing and CPU use with two to four stereo inputs."""

import argparse
import asyncio
import time
from contextlib import aclosing

import numpy as np

from streamblend.constants import FRAME_MS, FRAME_SAMPLES, SAMPLE_RATE, SILENCE
from streamblend.mixer import Channel, MixerEngine


async def feed(channel: Channel, frequency: int, frames: int, *, intermittent: bool) -> None:
    """Feed precomputed tones with speech-like pauses on channel one."""
    phase = np.arange(FRAME_SAMPLES) / SAMPLE_RATE * 2 * np.pi * frequency
    tone = np.repeat((8000 * np.sin(phase)).astype("<i2"), 2).tobytes()
    for index in range(frames):
        await channel.buffer.put(SILENCE if intermittent and index % 125 >= 40 else tone)


async def measure(seconds: int, channels: int) -> None:
    """Measure the shared clock, consumer deliveries and producer sample counts."""
    mixer = MixerEngine(channels)
    frames = seconds * 1000 // FRAME_MS
    delivered = 0
    start = time.monotonic()
    cpu_start = time.process_time()
    async with asyncio.TaskGroup() as tasks, aclosing(mixer.stream()) as listener:
        for i, channel in enumerate(mixer.channels):
            tasks.create_task(feed(channel, 450 * (i + 1), frames, intermittent=i == 0))
        while any(channel.consumed < frames * FRAME_SAMPLES for channel in mixer.channels):
            await anext(listener)
            delivered += 1
    elapsed = time.monotonic() - start
    cpu = time.process_time() - cpu_start
    # The first frame is due immediately rather than after a full period.
    drift = elapsed * 1000 - (frames - 1) * FRAME_MS
    print(
        f"{channels} channels, {seconds} s audio, {elapsed:.3f} s real time, "
        f"{cpu:.3f} s CPU, {cpu / elapsed:.2%} of one core\n"
        f"{delivered}/{frames} frames received, final clock deviation {drift:+.1f} ms"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--channels", type=int, choices=(2, 3, 4), default=2)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be positive")
    asyncio.run(measure(args.seconds, args.channels))
