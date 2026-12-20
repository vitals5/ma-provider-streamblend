# StreamBlend

[Deutsche Anleitung](README.de.md) · [Test checklist](docs/TEST.md) · [Changes](CHANGELOG.md)

Listen to an audiobook and music on one speaker. StreamBlend adds two to four independent
players to Music Assistant (MA). Each has its own queue, volume, mute and transport controls.
One shared live source sends their mix to a speaker or group. Lower the music automatically
during speech, or mix everything at the levels you choose.

**[0.4.0](https://github.com/vitals5/ma-provider-streamblend/releases/tag/v0.4.0)** · Python 3.14 · Apache 2.0 · Domain `streamblend`.
This is the first public release. The provider is marked alpha in Music Assistant.
The test suite passed on MA 2.11.1 and 2.12.0.dev2026121903.
It runs inside MA and uses the server's NumPy and FFmpeg.

```mermaid
flowchart LR
  A[1 · Audiobook] --> M[StreamBlend mixer]
  B[2 · Music] --> M
  C[3 and 4 · Optional] --> M
  M --> O[StreamBlend Mix Output] --> D[Speaker or group]
```

## Try it on Home Assistant OS

1. Install **Music Assistant DEV SERVER** from the [official app repository](https://github.com/music-assistant/home-assistant-addon/tree/main/music_assistant_dev).
   Enable advanced mode in your Home Assistant profile if needed. The dev app has separate
   accounts, settings and library data. Stop your regular MA app before starting the dev
   app to avoid conflicting ports. Temporarily disable its watchdog and auto-start.
2. In the dev app configuration set `provider_repo` to
   `vitals5/ma-provider-streamblend@main`. Leave `server_repo` and `frontend_repo` empty,
   and safe mode off. Start or restart the app. Check **Provider repository fetched** and
   the commit in its log. Each restart fetches main. For repeatable tests replace
   `main` with a full commit ID.
3. Open the dev server. Create the administrator account if needed. Add a speaker
   and a music source. Check direct playback first.
4. Open **Settings → Players → Player providers → Add player support** and add
   **StreamBlend** once. The two inputs and live source appear together.
5. Keep the speaker volume low. Select the speaker, open **Live sources** and play
   **StreamBlend Mix Output**. Empty queues produce silence.
6. Select **StreamBlend Ch 1 (Primary)** and play a book. Select **StreamBlend Ch 2
   (Background)** and start a playlist. Try 40% on the background. Control chapters,
   pause and seeking on channel 1. The speaker controls overall volume.

![Live sources on the selected demo player, with StreamBlend Mix Output](docs/live-source.png)

To return to normal use, stop the dev app and restore the usual MA app, watchdog and
auto-start settings. The regular app cannot import the test ZIP. A separate local app
can also be built with `python3 scripts/package_haos.py StreamBlend-HAOS-Test.zip`.
See [local app instructions in German](README.de.md#alternative-mit-lokaler-test-app-auf-home-assistant-os).

[See the two input players on the Discover page](docs/inputs.png).

## Start input queues with the mix

On `main`, **Start input queues with the mix** is enabled by default. This option is
not included in 0.4.0. Queue a book on channel 1 and music on channel 2, then select
**StreamBlend Mix Output** on your speaker. Each new selection on the first speaker
starts queued items and resumes paused inputs, including ones you paused manually.
Empty and finished queues stay silent. Running inputs continue uninterrupted.

This also applies when an input opens the mix on your chosen speaker. A second
listener joining the mix leaves the channels alone. To start each input yourself,
turn the option off under **Settings → Players → Player providers → StreamBlend**.

## Let an input start the speaker

Open **Settings → Players → Player providers → StreamBlend**. Set **Start the mix on**
to the desired speaker and save. Start an input while the speaker is idle. Leave this
on **Manual selection** to keep routing by hand.

![StreamBlend settings with the audiobook preset and a demo output selected](docs/settings.png)

- Automatic routing runs only if nobody is listening. It skips unavailable speakers,
  synced members and StreamBlend's own inputs. Choose a group directly for group playback.
- Playing and paused targets are protected by default. **Replace playback on the selected
  speaker** under advanced settings allows interruption. To retry after a busy speaker
  becomes free, press play on the waiting input or start the mix manually.
- Changing levels, presets, ducking or timer settings keeps the current stream open.
  Changing channel count or channel names reloads the provider. Use comma-separated
  names, leaving a name empty to keep its default. Volume and mute are saved per channel.
- All listeners hear the same mix. Disconnecting the last listener freezes all inputs.
  On a transport reconnect within the same MA session, inputs stay paused by default.
  Disable the disconnect pause to resume previously playing inputs on that reconnect.
  Manually paused inputs stay paused until you press play or select the mix again.

## Presets and controls

Selecting a different preset and saving applies these starting values once. Adjust levels
afterwards. To reapply one, save **Keep current levels** first and then select the preset.
A preset can raise the volume. It never unmutes a channel or turns on the timer.

| Preset | Channel 1 | Each background | Ducking |
| --- | ---: | ---: | ---: |
| Audiobook and music | 100 | 40 | −12 dB |
| Audiobook and nature | 100 | 50 | −6 dB |
| Podcast and music | 100 | 35 | −18 dB |
| Free mix | 80 | 80 | Off |
| Bedtime | 80 | 30 | −8 dB |

- **Pause background with channel 1** links explicit pause and resume. Backgrounds
  you already paused stay paused. **Stop background when channel 1 finishes** waits
  three seconds after natural playback ends to allow the next queue item to start.
  Turn off repeat and autoplay if you want a definite end.
- **Sleep timer** runs for 1–480 minutes, including pauses. Zero disables it. It starts
  with the first playing input and listener. Changing its duration restarts it during
  playback. The last disconnect cancels the countdown. The next session starts a new one.
  The mix fades over the final 15 seconds by default (adjustable from 0 to 120 seconds),
  pauses all channels and releases the mix on **all** connected players.
- **Advanced settings** control speech detection after channel 1 volume and mute.
  The defaults are −35 dBFS RMS, −12 dB reduction, 50 ms attack, 400 ms hold and
  1,000 ms release. Lower the threshold to detect quieter narration.
- For a Home Assistant button, enable the [MA integration](https://www.home-assistant.io/integrations/music_assistant/)
  for the server with StreamBlend and configure a default speaker. Paste the
  [example script](docs/home-assistant.yaml) in the script YAML editor. Replace both
  example entity IDs everywhere and both MA library URIs. It replaces both input queues.
  The second action waits up to 20 seconds for the audiobook player to start.

## Compatibility and support

| Output | Observed on one Bose SoundTouch |
| --- | --- |
| DLNA | 0.4.0 confirmed on Home Assistant OS with an audiobook and a background playlist. MA started the next background track. |
| Sendspin via AirPlay bridge | Gaps and delayed start on 0.1.0. Retest pending. |
| Direct AirPlay / RAOP | Audible with stuttering on 0.4.0. Playback was smooth after switching back to DLNA. |

Choose a working **Preferred output protocol** in the speaker's settings. This affects
all sources on that speaker. A group can override it. MA selects the protocol before
it requests audio. StreamBlend cannot detect what you hear. Retest other protocols on
your device. Successful server tests do not establish device compatibility.

**AirPlay experiment on main** (after 0.4.0). The initial 400 ms lead alone
helped at startup on the Bose, but playback later stuttered. With **AirPlay 1
(RAOP) buffer** enabled, direct RAOP streams still begin with 400 ms of silence.
The sender can now fall up to 400 ms behind on reads without losing frames.
When scheduling delays of up to 200 ms occur close together, the shared clock
delivers up to four overdue frames per pass, bounded by elapsed wall time.
The lead can add about 400 ms of latency. A retest after a long pause on the
Bose SoundTouch is pending.

Play the mix for at least two minutes, note the time of any gaps and **stop the
mix on the speaker**. Look for `StreamBlend AirPlay RAOP closed` in the normal
server log. Each request reports its duration, live audio delivered without the
lead, longest delivery gap in milliseconds, dropped and flushed frames, clock
resets and missing input audio in milliseconds per channel. `signal` counts the
seconds of 20 ms frames with a peak above −60 dBFS at the provider's output.
Repeat after MA has released the paused inputs (30 seconds by default).
Select the mix again on the speaker and stop it to collect the second report.

If there is no sound, check direct playback, the selected live source, input mute and volume.
Start one track and wait 15 seconds. Set the **StreamBlend** provider log level to **Debug**.
Reconnect the mix and look for `StreamBlend Mix Output`, `signal` or `near silence`.
The first peak report arrives after five seconds, then only changes are logged.
The closing report gives cumulative dropped output frames and clock resets since load.
Restore normal logging afterwards. [Report an issue](https://github.com/vitals5/ma-provider-streamblend/issues/new/choose)
with the server and provider versions, protocol and redacted excerpts only.

## Development

Based on the [community template](https://github.com/music-assistant/community-provider-template).
Use Python 3.14, Git, uv and FFmpeg 8 or later. Run `uv sync --locked` and `scripts/run.sh`,
then open [the local server](http://localhost:8095). Its data lives in `.data/`.

The virtual inputs render their own queues as native MA protocols with track-by-track
playback. Transitions may have a short gap. A shared clock consumes 20 ms blocks of
48 kHz stereo PCM. Each input buffers up to 300 ms. The mixer sums float32 samples
with squared gain, sample-interpolated ducking and a −0.5 dBFS limiter. Each listener
can queue four s16le frames, or twenty with the RAOP buffer, before dropping the
oldest. External player buffers add latency.

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run codespell
uv run pytest -q
uv run python -m scripts.benchmark --channels 2 --seconds 180
uv run python -m scripts.soak --hours 2
STREAMBLEND_SOAK_MINUTES=2 uv run pytest tests/test_soak.py --timeout=160
```

The accelerated simulation checks PCM continuity. The opt-in wall-clock test runs a book
and three generated playlist tracks through MA and FFmpeg, then checks the sleep timer.
For two hours use 120 minutes and `--timeout=7300`. Verify FFmpeg is installed so those
tests run. See the [release checklist](docs/TEST.md) and [catalog rules](https://github.com/music-assistant/.github/blob/main/COMMUNITY_CATALOG_RULES.md).
