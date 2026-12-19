"""Optional wall-clock test with an MA audiobook, playlist, fade and real timer."""

from __future__ import annotations

import asyncio
import os
import shutil
from contextlib import aclosing
from typing import TYPE_CHECKING, cast

import numpy as np
import pytest
from music_assistant_models.enums import MediaType, PlaybackState
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.models.music_provider import MusicProvider
from streamblend.constants import SAMPLE_RATE
from streamblend.source import pcm_format
from tests import DOMAIN

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from music_assistant.mass import MusicAssistant
    from streamblend import StreamBlendProvider

MINUTES = int(os.environ.get("STREAMBLEND_SOAK_MINUTES", "0"))


@pytest.mark.skipif(not MINUTES or not shutil.which("ffmpeg"), reason="Opt-in real-time soak")
async def test_wall_clock_soak(mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run simultaneous queues until the live mix fades and both channels pause."""
    step = await mass.config.setup_provider(DOMAIN)
    assert step.result
    provider = cast("StreamBlendProvider", mass.get_provider(step.result["instance_id"]))
    await provider.discover_players()
    await mass.config.save_provider_config(
        DOMAIN, {"sleep_minutes": MINUTES, "fade_seconds": 5}, provider.instance_id
    )
    await mass.config.setup_provider("test")
    library = mass.get_provider("test")
    assert isinstance(library, MusicProvider)
    book = await library.get_audiobook("0")
    duration = 60 * MINUTES
    book.duration = duration + 60
    tracks = [await library.get_track(f"0_0_{n}") for n in range(3)]
    for track in tracks:
        track.duration = duration // 3 + 5

    async def describe(item_id: str, media_type: MediaType) -> StreamDetails:
        return StreamDetails(
            provider="test",
            item_id=item_id,
            media_type=media_type,
            audio_format=pcm_format(),
            duration=book.duration if media_type == MediaType.AUDIOBOOK else tracks[0].duration,
        )

    async def tones(streamdetails: StreamDetails, seek_position: int = 0) -> AsyncGenerator[bytes]:
        hz = 400 if streamdetails.media_type == MediaType.AUDIOBOOK else 850
        wave = np.sin(np.arange(SAMPLE_RATE) * (2 * np.pi * hz / SAMPLE_RATE))
        second = np.repeat((wave * 8000).astype("<i2"), 2).tobytes()
        for _ in range(int(streamdetails.duration or 0) - seek_position):
            yield second

    monkeypatch.setattr(library, "get_stream_details", describe)
    monkeypatch.setattr(library, "get_audio_stream", tones)
    voice, music = provider.inputs
    assert voice.player
    assert music.player
    queue = mass.player_queues.get(music.player.player_id)
    assert queue
    async with asyncio.timeout(duration + 20), aclosing(provider.mixer.stream()) as stream:
        await anext(stream)
        await mass.player_queues.play_media(voice.player.player_id, book)
        await mass.player_queues.play_media(queue.queue_id, [*tracks])
        peaks = []
        while voice.playback_state == PlaybackState.PLAYING:
            frame = await anext(stream)
            peaks.append(int(np.frombuffer(frame, "<i2").max()))
        assert voice.playback_state == PlaybackState.PAUSED
        assert music.playback_state == PlaybackState.PAUSED
        assert queue.current_index == 2
        assert duration * 0.97 < voice.elapsed_time <= duration + 0.1
        assert max(peaks[-50:]) < max(peaks) // 3
        assert max(peaks[-500:-300]) > 5000
