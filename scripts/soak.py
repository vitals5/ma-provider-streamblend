"""Simulate hours of PCM in memory without delaying for a hardware clock."""

import argparse
import asyncio
import resource
import time

import numpy as np

from streamblend.constants import FRAME_MS, FRAME_SAMPLES, SAMPLE_RATE, SILENCE
from streamblend.mixer import MixerEngine


async def simulate(hours: int) -> None:
    """Mix a speech pattern over a repeating synthetic playlist and check both clocks."""
    mixer = MixerEngine(2)
    primary, music = mixer.channels
    phase = np.arange(FRAME_SAMPLES) * 2 * np.pi / SAMPLE_RATE
    speech, *playlist = [
        np.repeat((8000 * np.sin(hz * phase)).astype("<i2"), 2).tobytes()
        for hz in (400, 650, 850, 1050)
    ]
    total = hours * 3600000 // FRAME_MS
    start = time.monotonic()
    for tick in range(total):
        await primary.buffer.put(speech if tick % 150 < 85 else SILENCE)
        await music.buffer.put(playlist[(tick // 9000) % len(playlist)])
        if mixer.mix_frame() == SILENCE:
            raise RuntimeError(f"Unexpected silence at frame {tick}")
        if tick % 1000 == 0:
            await asyncio.sleep(0)
    if any(c.consumed != total * FRAME_SAMPLES for c in mixer.channels):
        raise RuntimeError("Channel clock mismatch")
    print(f"{total} simulated frames per channel in {time.monotonic() - start:.1f} s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=int, default=2)
    args = parser.parse_args()
    if args.hours < 1:
        parser.error("--hours must be positive")
    asyncio.run(simulate(args.hours))
    print("Maximum process RSS (KiB on Linux)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
