"""StreamBlend PCM format and timing."""

SAMPLE_RATE = 48_000
CHANNELS = 2
SAMPLE_BYTES = CHANNELS * 2
FRAME_MS = 20
# Reserve room for live PCM within MA's 500 ms initial burst.
RAOP_PREROLL_MS = 400
# Limit recovery to less than the 300 ms of available decoded input.
MAX_RECOVERY_SECONDS = 0.2
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
FRAME_BYTES = FRAME_SAMPLES * SAMPLE_BYTES
SILENCE = bytes(FRAME_BYTES)
OUTPUT_ID = "mix"
OUTPUT_NAME = "StreamBlend Mix Output"
