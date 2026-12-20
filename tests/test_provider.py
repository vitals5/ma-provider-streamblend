"""Integration with a running Music Assistant and its real player registry."""

from __future__ import annotations

import asyncio
import shutil
from contextlib import aclosing
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import numpy as np
import pytest
from music_assistant_models.enums import (
    ContentType,
    EventType,
    MediaType,
    PlaybackState,
    ProviderTier,
    QueueOption,
)
from music_assistant_models.errors import InvalidConfigValueError, PlayerCommandFailed
from music_assistant_models.player import PlayerMedia
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.models.music_provider import MusicProvider
from music_assistant.models.player_provider import PlayerProvider
from streamblend.constants import FRAME_BYTES, SAMPLE_RATE, SILENCE
from streamblend.source import pcm_format
from tests import DOMAIN

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from music_assistant_models.media_items import AudioFormat

    from music_assistant.mass import MusicAssistant
    from streamblend import StreamBlendProvider


@pytest.fixture
async def provider(mass: MusicAssistant) -> StreamBlendProvider:
    """Load through the official community provider setup flow."""
    assert mass.get_provider_manifest(DOMAIN).tier == ProviderTier.COMMUNITY
    step = await mass.config.setup_provider(DOMAIN)
    assert step.result is not None
    instance = cast("StreamBlendProvider", mass.get_provider(step.result["instance_id"]))
    await instance.discover_players()
    return instance


async def test_registration_and_loopback(
    mass: MusicAssistant, provider: StreamBlendProvider
) -> None:
    """Register independent players, expose one live source and refuse feedback."""
    await provider.discover_players()
    assert len(provider.inputs) == 2
    assert provider in mass.players.get_audio_source_providers()
    (source,) = await provider.get_audio_sources()
    assert source.can_initiate
    assert not source.exclusive
    assert source.uri
    for channel in provider.inputs:
        assert channel.player is not None
        assert mass.player_queues.get(channel.player.player_id)
        with pytest.raises(PlayerCommandFailed, match="StreamBlend"):
            await channel.play_media(PlayerMedia(uri=source.uri, media_type=MediaType.AUDIO_SOURCE))
        with pytest.raises(PlayerCommandFailed, match="StreamBlend"):
            await mass.players.select_source(channel.player.player_id, source.uri)
        with pytest.raises(RuntimeError, match="StreamBlend"):
            await provider.on_source_selected(source.item_id, channel.protocol_id, "group", "test")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA decoding needs FFmpeg")
@pytest.mark.parametrize("order", ["listener_first", "queue_first"])
async def test_audiobook_queue(
    mass: MusicAssistant, provider: StreamBlendProvider, order: str
) -> None:
    """Play a real MA test audiobook through FFmpeg, pause, resume and seek."""
    await mass.config.setup_provider("test")
    library = mass.get_provider("test")
    assert isinstance(library, MusicProvider)
    book = await library.get_audiobook("0")
    channel = provider.inputs[0]
    assert channel.player
    queue = mass.player_queues.get(channel.player.player_id)
    assert queue
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    async with aclosing(provider.get_audio_stream(details)) as mix:
        if order == "listener_first":
            await anext(mix)
        expected = PlaybackState.PAUSED if order == "queue_first" else PlaybackState.PLAYING
        async with mass.players.wait_for_player_update(
            channel.player.player_id, "playback_state", expected
        ):
            await mass.player_queues.play_media(queue.queue_id, book)
        if order == "queue_first":
            assert channel.elapsed_time == 0
        async with asyncio.timeout(12):
            while channel.elapsed_time < 0.1:
                await anext(mix)
        await mass.player_queues.pause(queue.queue_id)
        assert channel.playback_state == PlaybackState.PAUSED
        position = channel.elapsed_time
        await anext(mix)
        await anext(mix)
        assert channel.elapsed_time == position
        await mass.player_queues.play(queue.queue_id)
        async with asyncio.timeout(5):
            while channel.elapsed_time <= position:
                await anext(mix)
        await mass.player_queues.seek(queue.queue_id, 30)
        async with asyncio.timeout(10):
            while queue.elapsed_time < 30 or channel.elapsed_time == 0:
                await anext(mix)
        assert 30 <= queue.elapsed_time < 33
        assert channel.elapsed_time < 3
        await mass.player_queues.stop(queue.queue_id)


async def test_config_reload_and_live_source(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that saved settings take effect and MA consumes the advertised PCM."""
    instance_id = provider.instance_id
    await mass.config.save_provider_config(
        DOMAIN,
        {
            "channel_count": 4,
            "channel_names": "Book, Rain, , Birds",
            "ducking_enabled": False,
            "pause_inputs_on_disconnect": False,
        },
        instance_id,
    )
    # MA debounces provider reloads after configuration changes.
    changed = asyncio.Event()
    unsubscribe = mass.subscribe(lambda _: changed.set(), EventType.PROVIDERS_UPDATED)
    try:
        async with asyncio.timeout(8):
            while (reloaded := mass.get_provider(instance_id)) is None or reloaded is provider:
                await changed.wait()
                changed.clear()
    finally:
        unsubscribe()
    updated = cast("StreamBlendProvider", reloaded)
    await updated.discover_players()
    assert [channel.name for channel in updated.inputs] == [
        "Book",
        "Rain",
        "StreamBlend Ch 3 (Background)",
        "Birds",
    ]
    assert not updated.mixer.ducker.settings.enabled
    details = await updated.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    async with aclosing(
        mass.streams.audio.get_audio_source_stream(details, details.audio_format)
    ) as stream:
        async with asyncio.timeout(3):
            assert not any(await anext(stream))
        assert bool(updated.mixer.listening)
    assert not updated.mixer.listening

    async def decode(*_args: object) -> AsyncGenerator[bytes]:
        while True:
            yield SILENCE

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    channel = updated.inputs[3]
    await channel.play_media(PlayerMedia(uri="auto-resume"))
    async with aclosing(updated.get_audio_stream(details)) as mix:
        await anext(mix)
    position = channel.elapsed_time
    await asyncio.sleep(0.05)
    assert channel.elapsed_time == position
    async with aclosing(updated.get_audio_stream(details)) as mix:
        await anext(mix)
        assert channel.elapsed_time > position
    await channel.stop()


async def test_transport_and_disconnect(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise a fast decoder, immediate flush, seek isolation and reconnect."""
    channel = provider.inputs[0]
    reads: list[str] = []
    closed: list[str] = []

    async def decode(media: PlayerMedia, fmt: AudioFormat, player_id: str) -> AsyncGenerator[bytes]:
        assert fmt.sample_rate == 48000
        assert fmt.channels == 2
        assert fmt.content_type == ContentType.PCM_S16LE
        assert player_id == channel.protocol_id
        try:
            frame = (b"\x01\x00" if media.uri == "before" else b"\x02\x00") * 1920
            while True:
                reads.append(media.uri)
                yield frame
        finally:
            closed.append(media.uri)

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    await channel.play_media(PlayerMedia(uri="before"))
    await asyncio.sleep(0)
    assert not reads
    assert channel.elapsed_time == 0
    async with aclosing(provider.get_audio_stream(details)) as mix:
        assert (await anext(mix))[0] == 1
        await channel.pause()
        assert 1 <= len(reads) <= 17
        position = channel.elapsed_time
        assert channel.channel.buffer.pop() is None
        assert await anext(mix) == SILENCE
        assert channel.elapsed_time == position
        await channel.play_media(PlayerMedia(uri="after"))
        assert closed == ["before"]
        assert channel.elapsed_time == 0
        assert (await anext(mix))[0] == 2
        await channel.volume_mute(muted=True)
        assert await anext(mix) == SILENCE
        await channel.volume_mute(muted=False)
    assert channel.playback_state == PlaybackState.PAUSED
    position = channel.elapsed_time
    async with aclosing(provider.get_audio_stream(details)) as mix:
        assert await anext(mix) == SILENCE
        assert channel.elapsed_time == position
        await channel.play()
        assert (await anext(mix))[0] == 2
        await channel.stop()
        assert await anext(mix) == SILENCE
    assert closed == ["before", "after"]


async def test_partial_frame_and_eof(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An uneven chunk boundary and zero-padding must not affect media time."""
    channel = provider.inputs[0]
    data = b"\x01\x00" * 2160

    async def decode(*_args: object) -> AsyncGenerator[bytes]:
        yield data[:13]
        yield data[13:4000]
        yield data[4000:]

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    await channel.play_media(PlayerMedia(uri="finite"))
    async with aclosing(provider.get_audio_stream(details)) as mix:
        assert await anext(mix) == data[:3840]
        assert await anext(mix) == data[3840:].ljust(3840, b"\x00")
        assert await anext(mix) == SILENCE
        assert channel.playback_state == PlaybackState.IDLE
        assert channel.elapsed_time == 1080 / 48000


async def test_group_loopback(mass: MusicAssistant, provider: StreamBlendProvider) -> None:
    """A group's shared PCM URI must not hide a recursive source."""
    mass.players.audio_sources.start("group", provider.output, provider.instance_id)
    try:
        with pytest.raises(PlayerCommandFailed, match="StreamBlend"):
            await provider.inputs[0].play_media(
                PlayerMedia(uri="shared", source_id="group", media_type=MediaType.FLOW_STREAM)
            )
    finally:
        mass.players.audio_sources.end("group")


async def test_config_limits(provider: StreamBlendProvider) -> None:
    """Reject invalid API values before they can disable the audio clock."""
    entries = {entry.key: entry for entry in await provider.get_config_entries()}
    for key, invalid in (
        ("channel_count", 1),
        ("channel_count", 5),
        ("ducking_attack_ms", 0),
        ("ducking_release_ms", 0),
        ("ducking_reduction_db", 1.0),
    ):
        with pytest.raises(InvalidConfigValueError):
            entries[key].parse_value(invalid)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA decoding needs FFmpeg")
async def test_two_queue_audio(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify both tones through MA's queues, FFmpeg and live-source PCM path."""
    await mass.config.setup_provider("test")
    library = mass.get_provider("test")
    assert isinstance(library, MusicProvider)
    book = await library.get_audiobook("0")
    music = await library.get_track("0_0_0")

    async def describe(item_id: str, media_type: MediaType) -> StreamDetails:
        return StreamDetails(
            provider="test",
            item_id=item_id,
            media_type=media_type,
            audio_format=pcm_format(),
            duration=60,
            can_seek=True,
            allow_seek=True,
        )

    async def tones(streamdetails: StreamDetails, seek_position: int = 0) -> AsyncGenerator[bytes]:
        hz = 400 if streamdetails.media_type == MediaType.AUDIOBOOK else 850
        wave = np.sin(np.arange(SAMPLE_RATE) * (2 * np.pi * hz / SAMPLE_RATE))
        second = np.repeat((wave * 8000).astype("<i2"), 2).tobytes()
        for _ in range(60 - seek_position):
            yield second

    monkeypatch.setattr(library, "get_stream_details", describe)
    monkeypatch.setattr(library, "get_audio_stream", tones)
    voice, background = provider.inputs
    assert voice.player
    assert background.player
    first = mass.player_queues.get(voice.player.player_id)
    second = mass.player_queues.get(background.player.player_id)
    assert first
    assert second
    assert first.queue_id != second.queue_id
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    async with aclosing(
        mass.streams.audio.get_audio_source_stream(details, pcm_format())
    ) as stream:
        await anext(stream)
        await mass.player_queues.play_media(first.queue_id, book)
        await mass.player_queues.play_media(second.queue_id, music)
        async with asyncio.timeout(12):
            while min(voice.elapsed_time, background.elapsed_time) < 0.25:
                await anext(stream)
        assert first.current_item
        assert first.current_item.media_item
        assert first.current_item.media_item.metadata.chapters == book.metadata.chapters
        frame = await anext(stream)
        speech, bed = tone_levels(frame)
        assert speech > 1000
        assert bed > 100
        assert bed / speech == pytest.approx(10 ** (-12 / 20), abs=0.04)
        await mass.player_queues.pause(first.queue_id)
        held = voice.elapsed_time
        music_start = background.elapsed_time
        async with asyncio.timeout(5):
            while background.elapsed_time < music_start + 1.5:
                await anext(stream)
        assert voice.elapsed_time == held
        silent, recovered = tone_levels(await anext(stream))
        assert silent < 10
        assert recovered / bed == pytest.approx(10 ** (12 / 20), rel=0.04)
        await mass.player_queues.stop(first.queue_id)
        await mass.player_queues.stop(second.queue_id)


def tone_levels(frame: bytes) -> tuple[float, float]:
    """Measure the amplitudes at 400 and 850 Hz in a stereo output frame."""
    left = np.frombuffer(frame[:FRAME_BYTES], dtype="<i2")[::2]
    spectrum = 2 * np.abs(np.fft.rfft(left)) / len(left)
    return float(spectrum[8]), float(spectrum[17])


async def test_stop_during_seek(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow decoder close must not resurrect a seek superseded by stop."""
    closing = asyncio.Event()
    release = asyncio.Event()
    opened: list[str] = []

    async def decode(media: PlayerMedia, *_args: object) -> AsyncGenerator[bytes]:
        opened.append(media.uri)
        try:
            while True:
                yield SILENCE
        finally:
            closing.set()
            await release.wait()

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    player = provider.inputs[0]
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    await player.play_media(PlayerMedia(uri="initial"))
    async with aclosing(provider.get_audio_stream(details)) as mix:
        await anext(mix)
        seek = asyncio.create_task(player.play_media(PlayerMedia(uri="seek")))
        try:
            await asyncio.wait_for(closing.wait(), 2)
            await player.stop()
        finally:
            release.set()
            await seek
        await anext(mix)
        assert opened == ["initial"]
        assert player.playback_state == PlaybackState.IDLE


async def test_unload_during_playback(
    mass: MusicAssistant, provider: StreamBlendProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider reload releases blocked readers, even with multiple live consumers."""
    closed: set[str] = set()

    async def decode(media: PlayerMedia, *_args: object) -> AsyncGenerator[bytes]:
        try:
            while True:
                yield SILENCE
        finally:
            closed.add(media.uri)

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    for channel in provider.inputs:
        await channel.play_media(PlayerMedia(uri=channel.protocol_id))
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    async with (
        aclosing(provider.get_audio_stream(details)) as a,
        aclosing(provider.get_audio_stream(details)) as b,
    ):
        await asyncio.gather(anext(a), anext(b))
        await anext(a)
        await mass.unload_provider(provider.instance_id)
        assert closed == {channel.protocol_id for channel in provider.inputs}
        for stream in (a, b):
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
    assert not provider.mixer.listening


async def test_live_output_diagnostics(
    provider: StreamBlendProvider, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report silence and subsequent signal once each without changing PCM."""
    monkeypatch.setitem(provider.get_audio_stream.__globals__, "FRAME_MS", 5000)
    caplog.set_level("DEBUG", logger=provider.logger.name)
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    async with aclosing(provider.get_audio_stream(details)) as mix:
        assert await anext(mix) == SILENCE
        assert await anext(mix) == SILENCE
        frame = b"\x00\x80" * (FRAME_BYTES // 2)
        await provider.mixer.channels[0].buffer.put(frame)
        assert await anext(mix) != SILENCE
    assert caplog.text.count("Mix Output near silence") == 1
    assert "Mix Output signal" in caplog.text
    assert "Mix Output closed" in caplog.text


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA conversion needs FFmpeg")
async def test_live_conversion_after_silence(
    mass: MusicAssistant, provider: StreamBlendProvider
) -> None:
    """Verify a speaker requiring resampling receives audio after initial silence."""
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    target = pcm_format()
    target.sample_rate = 44100
    async with (
        asyncio.timeout(12),
        aclosing(
            mass.streams.audio.get_audio_source_stream(details, target, raise_on_error=True)
        ) as stream,
    ):
        assert not any(await anext(stream))
        for _ in range(10):
            await provider.mixer.channels[0].buffer.put(b"\x00\x20" * (FRAME_BYTES // 2))
        while True:
            if np.frombuffer(await anext(stream), dtype="<i2").max() > 4000:
                break


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA decoding needs FFmpeg")
async def test_playlist_advances(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reproduce the failed handover with two tracks on the background player."""
    await mass.config.setup_provider("test")
    library = mass.get_provider("test")
    assert isinstance(library, MusicProvider)
    tracks = [await library.get_track(f"0_0_{n}") for n in range(2)]
    for track in tracks:
        track.duration = 6

    async def describe(item_id: str, media_type: MediaType) -> StreamDetails:
        return StreamDetails(
            provider="test",
            item_id=item_id,
            media_type=media_type,
            audio_format=pcm_format(),
            duration=6,
        )

    async def tones(streamdetails: StreamDetails, seek_position: int = 0) -> AsyncGenerator[bytes]:
        hz = 400 if streamdetails.item_id.endswith("_0") else 850
        wave = np.sin(np.arange(SAMPLE_RATE) * (2 * np.pi * hz / SAMPLE_RATE))
        second = np.repeat((wave * 8000).astype("<i2"), 2).tobytes()
        for _ in range(6 - seek_position):
            yield second

    monkeypatch.setattr(library, "get_stream_details", describe)
    monkeypatch.setattr(library, "get_audio_stream", tones)
    bg = provider.inputs[1]
    assert bg.player
    queue = mass.player_queues.get(bg.player.player_id)
    assert queue
    async with asyncio.timeout(18), aclosing(provider.mixer.stream()) as stream:
        await anext(stream)
        await mass.player_queues.play_media(queue.queue_id, [*tracks])
        assert mass.player_queues.get_playback_protocol(queue.queue_id) is bg
        for index in range(2):
            while queue.current_index != index or tone_levels(await anext(stream))[index] < 1000:
                await anext(stream)
        assert "does not support enqueueing" not in caplog.text
        await mass.player_queues.stop(queue.queue_id)


async def test_live_settings_and_levels(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Apply presets and fine adjustments in place and restore muted levels after reload."""

    async def decode(*_args: object) -> AsyncGenerator[bytes]:
        while True:
            yield SILENCE

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    voice, music = provider.inputs
    async with aclosing(provider.mixer.stream()) as stream:
        await anext(stream)
        for channel in provider.inputs:
            await channel.play_media(PlayerMedia(uri=channel.protocol_id))
        await anext(stream)
        await mass.config.save_provider_config(
            DOMAIN, {"preset": "podcast", "link_pause": True}, provider.instance_id
        )
        assert music.volume_level == 35
        assert provider.mixer.ducker.settings.reduction_db == -18
        await voice.pause()
        assert str(music.playback_state) == PlaybackState.PAUSED
        await voice.play()
        assert str(music.playback_state) == PlaybackState.PLAYING
        await music.pause()
        await voice.pause()
        await voice.play()
        assert str(music.playback_state) == PlaybackState.PAUSED
        await music.volume_set(21)
        await music.volume_mute(muted=True)
        await mass.config.save_provider_config(
            DOMAIN, {"ducking_reduction_db": -9.0}, provider.instance_id
        )
        assert provider.mixer.ducker.settings.reduction_db == -9
        await asyncio.sleep(1.2)
        assert mass.get_provider(provider.instance_id) is provider
        assert voice.elapsed_time > 0.5
    await mass.load_provider_config(provider.config)
    loaded = cast("StreamBlendProvider", mass.get_provider(provider.instance_id))
    assert loaded is not provider
    assert loaded.inputs[1].volume_level == 21
    assert loaded.inputs[1].volume_muted


async def test_automatic_output_and_timer(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Route to a real MA demo player and release only that mix at timeout."""
    await mass.config.setup_provider("_demo_player_provider")
    demo = mass.get_provider("_demo_player_provider")
    assert isinstance(demo, PlayerProvider)
    await demo.discover_players()
    target = demo.get_protocol("demo_0")
    assert target
    assert target.player
    player_id = target.player.player_id
    entries = {entry.key: entry for entry in await provider.get_config_entries()}
    choices = {option.value for option in entries["target_player"].options}
    assert player_id in choices
    assert all(p.player and p.player.player_id not in choices for p in provider.inputs)
    await mass.config.save_provider_config(
        DOMAIN, {"target_player": player_id, "sleep_minutes": 1}, provider.instance_id
    )

    async def decode(*_args: object) -> AsyncGenerator[bytes]:
        while True:
            yield SILENCE

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    async with mass.players.wait_for_player_update(
        player_id, "playback_state", PlaybackState.PLAYING
    ):
        for channel in provider.inputs:
            await channel.play_media(PlayerMedia(uri=channel.protocol_id))
    assert mass.players.get_player_audio_source(player_id)
    assert not provider.mixer.fade_end
    async with aclosing(provider.mixer.stream()) as stream:
        await anext(stream)
        assert provider.mixer.fade_end is not None
        await provider.sleep_now()
        assert all(p.playback_state == PlaybackState.PAUSED for p in provider.inputs)
        assert mass.players.get_player_audio_source(player_id) is None
        assert provider.mixer.fade_end is None


async def test_stop_after_primary(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A natural primary EOF stops the background only when configured."""
    await mass.config.save_provider_config(DOMAIN, {"stop_background": True}, provider.instance_id)

    async def decode(media: PlayerMedia, *_args: object) -> AsyncGenerator[bytes]:
        yield SILENCE
        while media.uri == "music":
            yield SILENCE

    monkeypatch.setattr(mass.streams, "get_stream", decode)
    voice, music = provider.inputs
    async with aclosing(provider.mixer.stream()) as stream:
        await anext(stream)
        await music.play_media(PlayerMedia(uri="music"))
        await voice.play_media(PlayerMedia(uri="voice"))
        async with asyncio.timeout(6):
            while music.playback_state == PlaybackState.PLAYING:
                await anext(stream)
        assert str(music.playback_state) == PlaybackState.IDLE


async def test_busy_speaker_is_protected(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Leave other media playing unless a user opted into takeover."""
    await mass.config.setup_provider("_demo_player_provider")
    demo = mass.get_provider("_demo_player_provider")
    assert isinstance(demo, PlayerProvider)
    await demo.discover_players()
    target = demo.get_protocol("demo_0")
    assert target
    assert target.player
    player_id = target.player.player_id
    await mass.config.save_provider_config(
        DOMAIN, {"target_player": player_id}, provider.instance_id
    )
    calls = []

    async def select(player_id: str, source: str) -> None:
        calls.append((player_id, source))

    monkeypatch.setattr(mass.players, "select_source", select)
    monkeypatch.setattr(
        type(target.player), "playback_state", property(lambda _: PlaybackState.PLAYING)
    )
    channel = provider.inputs[0]
    await channel.play_media(PlayerMedia(uri="test"))
    await asyncio.sleep(0)
    assert not calls
    assert channel.waiting
    await mass.config.save_provider_config(DOMAIN, {"allow_takeover": True}, provider.instance_id)
    await channel.play()
    await asyncio.sleep(0)
    assert calls == [(player_id, provider.output.uri)]
    await channel.stop()


async def test_raop_preroll_is_per_listener(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only direct RAOP requests receive a lead, without ticking the input clocks."""
    await mass.config.setup_provider("_demo_player_provider")
    demo = mass.get_provider("_demo_player_provider")
    assert isinstance(demo, PlayerProvider)
    await demo.discover_players()
    target = demo.get_protocol("demo_0")
    assert target
    assert target.player
    player_id = target.player.player_id
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    other = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    session = mass.players.audio_sources.start(player_id, provider.output, provider.instance_id)
    session.attach_streamdetails(details)
    channel = provider.mixer.channels[0]
    tone = b"\x00\x10" * (FRAME_BYTES // 2)
    try:
        # Keep MA's real session lookup and substitute only the speaker's protocol.
        route = SimpleNamespace(
            provider=SimpleNamespace(domain="airplay"), protocol=SimpleNamespace(name="RAOP")
        )
        monkeypatch.setattr(type(target.player), "resolve_output_protocol", lambda _: route)
        await channel.buffer.put(tone)
        async with aclosing(provider.get_audio_stream(details)) as mix:
            for _ in range(20):
                assert await anext(mix) == SILENCE
            assert not provider.mixer.listening
            assert channel.consumed == 0
            assert await anext(mix) == tone
            # MA can stall the reader for longer than the standard four frames.
            sequence = [bytes([n, 0]) * (FRAME_BYTES // 2) for n in range(1, 9)]
            for frame in sequence:
                await channel.buffer.put(frame)
            async with asyncio.timeout(2):
                await channel.buffer.drained.wait()
                assert [await anext(mix) for _ in sequence] == sequence
        async with aclosing(provider.get_audio_stream(details)) as probe:
            assert await anext(probe) == SILENCE
        assert not provider.mixer.listening
        for domain, protocol, request in (
            ("airplay", "RAOP", other),
            ("airplay", "AIRPLAY2", details),
            ("dlna", "RAOP", details),
            ("sendspin", "RAOP", details),
        ):
            route.provider.domain = domain
            route.protocol.name = protocol
            await channel.buffer.put(tone)
            async with aclosing(provider.get_audio_stream(request)) as normal:
                assert await anext(normal) == tone
        route.provider.domain = "airplay"
        await mass.config.save_provider_config(
            DOMAIN, {"raop_preroll": False}, provider.instance_id
        )
        await channel.buffer.put(tone)
        async with aclosing(provider.get_audio_stream(details)) as normal:
            assert await anext(normal) == tone
    finally:
        mass.players.audio_sources.end(player_id)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA conversion needs FFmpeg")
async def test_raop_session_conversion(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify MA keeps the request identifiable through the 44.1 kHz FFmpeg path."""
    await mass.config.setup_provider("_demo_player_provider")
    demo = mass.get_provider("_demo_player_provider")
    assert isinstance(demo, PlayerProvider)
    await demo.discover_players()
    target = demo.get_protocol("demo_0")
    assert target
    assert target.player
    player_id = target.player.player_id
    session = mass.players.audio_sources.start(player_id, provider.output, provider.instance_id)
    assert provider.output.uri
    media = PlayerMedia(
        uri=provider.output.uri,
        source_id=player_id,
        media_type=MediaType.AUDIO_SOURCE,
        queue_session_id=session.playback_session_id,
    )
    fmt = pcm_format()
    fmt.sample_rate = 44100
    fmt.content_type = ContentType.PCM_F32LE
    fmt.bit_depth = 32
    caplog.set_level("INFO", logger=provider.logger.name)
    try:
        # Keep a real protocol for all MA player operations.
        monkeypatch.setattr(type(demo), "domain", property(lambda _: "airplay"))
        monkeypatch.setattr(target, "protocol", SimpleNamespace(name="RAOP"), raising=False)
        await provider.mixer.channels[0].buffer.put(b"\x00\x20" * (FRAME_BYTES // 2))
        silent_frames = 0
        async with (
            asyncio.timeout(6),
            aclosing(mass.streams.get_stream(media, fmt, target.protocol_id)) as mix,
        ):
            async for frame in mix:
                if np.frombuffer(frame, dtype="<f4").max() > 0.1:
                    break
                silent_frames += len(frame) // 8
        assert "AirPlay RAOP preroll 400 ms" in caplog.text
        assert "AirPlay RAOP closed | buffered=True" in caplog.text
        assert "signal=0.02s" in caplog.text
        assert "input_empty_ms=" in caplog.text
        assert abs(silent_frames - 17640) <= 882
        assert provider.mixer.channels[0].elapsed == 0.02
    finally:
        mass.players.audio_sources.end(player_id)


async def _queue_book_and_music(
    mass: MusicAssistant, provider: StreamBlendProvider
) -> tuple[str, str]:
    """Fill both inputs without starting playback."""
    await mass.config.setup_provider("test")
    library = mass.get_provider("test")
    assert isinstance(library, MusicProvider)
    voice, music = provider.inputs
    assert voice.player
    assert music.player
    book = mass.player_queues.get(voice.player.player_id)
    playlist = mass.player_queues.get(music.player.player_id)
    assert book
    assert playlist
    await mass.player_queues.play_media(
        book.queue_id, await library.get_audiobook("0"), option=QueueOption.ADD
    )
    await mass.player_queues.play_media(
        playlist.queue_id, await library.get_track("0_0_0"), option=QueueOption.ADD
    )
    assert book.items
    assert playlist.items
    assert voice.elapsed_time == music.elapsed_time == 0
    return book.queue_id, playlist.queue_id


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="MA decoding needs FFmpeg")
async def test_mix_starts_queued_inputs(
    mass: MusicAssistant, provider: StreamBlendProvider
) -> None:
    """A fresh selection starts both queues and a transport reconnect starts neither."""
    book_id, music_id = await _queue_book_and_music(mass, provider)
    voice, music = provider.inputs
    sessions = mass.players.audio_sources
    session = sessions.start("speaker", provider.output, provider.instance_id)
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    session.attach_streamdetails(details)
    try:
        async with asyncio.timeout(12), aclosing(provider.get_audio_stream(details)) as mix:
            while min(voice.elapsed_time, music.elapsed_time) < 0.2:
                await anext(mix)
            await mass.player_queues.pause(music_id)
            before = music.elapsed_time
            other = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
            async with aclosing(provider.get_audio_stream(other)) as joined:
                await anext(joined)
                await anext(joined)
                assert music.elapsed_time == before
            held = voice.elapsed_time
        async with aclosing(provider.get_audio_stream(details)) as reconnect:
            await anext(reconnect)
            await anext(reconnect)
            assert voice.elapsed_time == held
            assert music.elapsed_time == before
        sessions.start("speaker", provider.output, provider.instance_id)
        async with asyncio.timeout(8), aclosing(provider.get_audio_stream(details)) as restart:
            while voice.elapsed_time <= held or music.elapsed_time <= before:
                await anext(restart)
        # Reproduce the state after MA releases both protocols at the pause timeout.
        await mass.player_queues.stop(book_id)
        await mass.player_queues.stop(music_id)
        assert voice.playback_state == music.playback_state == PlaybackState.IDLE
        sessions.end("speaker")
        fresh = sessions.start("speaker", provider.output, provider.instance_id)
        details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
        fresh.attach_streamdetails(details)
        async with asyncio.timeout(12), aclosing(provider.get_audio_stream(details)) as resumed:
            while min(voice.elapsed_time, music.elapsed_time) < 0.2:
                await anext(resumed)
            await mass.player_queues.stop(book_id)
            await mass.player_queues.stop(music_id)
    finally:
        sessions.end("speaker")


async def test_mix_start_guards(
    mass: MusicAssistant,
    provider: StreamBlendProvider,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Skip empty and finished queues, isolate failures and cancel slow starts."""
    voice, music = provider.inputs
    assert voice.player
    assert music.player
    book = mass.player_queues.get(voice.player.player_id)
    playlist = mass.player_queues.get(music.player.player_id)
    assert book
    assert playlist
    requests: list[str] = []
    cancelled = asyncio.Event()

    async def play(queue_id: str) -> None:
        requests.append(queue_id)
        if queue_id == book.queue_id:
            raise PlayerCommandFailed("Input unavailable")
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(mass.player_queues, "play", play)
    details = await provider.get_stream_details("mix", MediaType.AUDIO_SOURCE)
    book.items = 1
    book.ended = True
    async with aclosing(provider.get_audio_stream(details)) as mix:
        await anext(mix)
        await anext(mix)
        assert not requests

    book.ended = False
    playlist.items = 1
    await mass.config.save_provider_config(
        DOMAIN, {"auto_start_inputs": False}, provider.instance_id
    )
    async with aclosing(provider.get_audio_stream(details)) as manual:
        await anext(manual)
        await anext(manual)
        assert not requests

    await mass.config.save_provider_config(
        DOMAIN, {"auto_start_inputs": True}, provider.instance_id
    )
    async with asyncio.timeout(2):
        async with aclosing(provider.get_audio_stream(details)) as automatic:
            assert await anext(automatic) == SILENCE
            assert await anext(automatic) == SILENCE
            assert set(requests) == {book.queue_id, playlist.queue_id}
            assert "StreamBlend could not start channel 1" in caplog.text
        await cancelled.wait()
