"""The non-exclusive live audio source exposed to Music Assistant."""

from __future__ import annotations

from music_assistant_models.enums import ContentType, MediaType, StreamType
from music_assistant_models.errors import MediaNotFoundError
from music_assistant_models.media_items import AudioFormat, AudioSource, ProviderMapping
from music_assistant_models.streamdetails import StreamDetails, StreamMetadata

from .constants import CHANNELS, OUTPUT_ID, OUTPUT_NAME, SAMPLE_RATE


def pcm_format() -> AudioFormat:
    """Return a fresh format because MA may annotate individual streams."""
    return AudioFormat(
        content_type=ContentType.PCM_S16LE, sample_rate=SAMPLE_RATE, bit_depth=16, channels=CHANNELS
    )


def mix_output_source(domain: str, instance_id: str) -> AudioSource:
    """Build the live input selectable by multiple real players and groups."""
    return AudioSource(
        item_id=OUTPUT_ID,
        provider=instance_id,
        name=OUTPUT_NAME,
        provider_mappings={
            ProviderMapping(
                item_id=OUTPUT_ID,
                provider_domain=domain,
                provider_instance=instance_id,
                audio_format=pcm_format(),
            )
        },
        can_initiate=True,
        exclusive=False,
    )


def stream_details(instance_id: str, item_id: str, media_type: MediaType) -> StreamDetails:
    """Describe the mix without opening a listener."""
    if item_id != OUTPUT_ID or media_type != MediaType.AUDIO_SOURCE:
        raise MediaNotFoundError(f"Unknown StreamBlend source {item_id}")
    return StreamDetails(
        provider=instance_id,
        item_id=item_id,
        audio_format=pcm_format(),
        decoded_audio_format=pcm_format(),
        media_type=media_type,
        stream_type=StreamType.CUSTOM,
        stream_metadata=StreamMetadata(title=OUTPUT_NAME),
        can_seek=False,
    )
