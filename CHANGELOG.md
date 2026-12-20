# Changes

## 0.5.0 · Automatic input start and AirPlay playback

- Selecting **StreamBlend Mix Output** on the first speaker now starts queued
  items and resumes paused inputs. Empty and finished queues stay silent.
  Disable **Start input queues with the mix** to keep manual control.
- Joining a running mix or reconnecting within the same session preserves
  manual pauses. A new selection also restarts inputs after MA releases them.
- Direct AirPlay 1 (RAOP) playback now recovers from short scheduling delays
  without losing time on repeated stalls. The optional buffer is on by default
  and can add about 400 ms of latency.
- The server log reports signal duration, delivery gaps, dropped frames, clock
  resets and input underruns when a direct RAOP stream closes.
- Tested on a Bose SoundTouch via DLNA and direct AirPlay 1 on Home Assistant OS.
  The AirPlay mix ran for over 19 minutes without dropped frames or clock resets.
  Both inputs started again after a ten-minute break. Sendspin bridge retest pending.

## 0.4.0 · First public release

- Fixed automatic queue transitions on independent inputs, including the second
  background track. Added support for MA 2.11 player IDs.
- Added optional output selection with takeover protection, five presets, linked
  pause, end-of-queue stop and a shared sleep timer with fade.
- Kept channel levels and mute settings across reloads. Changing ducking, presets
  and timer options no longer restarts the provider.
- Added a four-frame output queue, dropped-frame and clock counters, debug-only
  signal reports, English and German guides, and a Home Assistant script example.
- Verified audiobook and background playback over DLNA on a Bose SoundTouch with
  Home Assistant OS. MA started the next background track without the enqueue error.
- Known limitation: the output protocol and downstream buffering are controlled by
  Music Assistant and the speaker. Retesting AirPlay and Sendspin is pending.

## 0.1.0 · Initial test build

- Added two to four independent MA queues, real-time PCM mixing, sidechain ducking,
  a shared live source, feedback protection and listener-aware playback.
