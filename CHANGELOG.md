# Changes

## 0.4.0 · Candidate for hardware testing

- Fixed automatic queue transitions on independent inputs, including the second
  background track. Added support for MA 2.11 player IDs.
- Added optional output selection with takeover protection, five presets, linked
  pause, end-of-queue stop and a shared sleep timer with fade.
- Kept channel levels and mute settings across reloads. Changing ducking, presets
  and timer options no longer restarts the provider.
- Added a four-frame output queue, dropped-frame and clock counters, debug-only
  signal reports, English and German guides, and a Home Assistant script example.
- Known limitation: the output protocol and downstream buffering are controlled by
  Music Assistant and the speaker. Retesting AirPlay and Sendspin is pending.

## 0.1.0 · Initial test build

- Added two to four independent MA queues, real-time PCM mixing, sidechain ducking,
  a shared live source, feedback protection and listener-aware playback.
