"""Bounded input and transport behavior."""

import asyncio

from streamblend.constants import FRAME_BYTES, SILENCE
from streamblend.mixer import RingBuffer

AUDIO = b"\x01" * FRAME_BYTES


async def test_flush() -> None:
    """Discard live audio and any decoder resume position."""
    buffer = RingBuffer()
    await buffer.put(AUDIO)
    buffer.flush()
    assert buffer.pop() is None
    await buffer.put(AUDIO)
    buffer.pause()
    buffer.flush()
    buffer.resume()
    assert buffer.pop() is None
    assert buffer.drained.is_set()


async def test_backpressure_and_pause() -> None:
    """A paused producer cannot repopulate the live queue until resumed."""
    buffer = RingBuffer(capacity=1)
    await buffer.put(AUDIO)
    writer = asyncio.create_task(buffer.put(SILENCE))
    await asyncio.sleep(0)
    assert not writer.done()
    buffer.pause()
    assert buffer.pop() is None
    await asyncio.sleep(0)
    assert not writer.done()
    buffer.resume()
    assert buffer.pop() == AUDIO
    await asyncio.wait_for(writer, 0.5)
    assert buffer.pop() == SILENCE
    assert buffer.drained.is_set()
