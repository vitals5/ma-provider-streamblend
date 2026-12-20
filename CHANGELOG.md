# Changes

## Unreleased

- Fixed cumulative timing loss when short scheduling delays occur close
  together during RAOP playback. The closing log includes the duration of
  frames with a signal above −60 dBFS to help diagnose silence after a pause.
- Selecting the mix on the first speaker now starts unfinished input queues
  by default. Disable **Start input queues with the mix** for manual control.
  Joining a running mix or reconnecting within a session preserves manual pauses.
- Direct AirPlay 1 (RAOP) playback now retains up to 400 ms of pending frames
  and recovers from short scheduling delays. The initial 400 ms lead alone
  did not prevent stuttering on a Bose SoundTouch. A receiver retest is pending.
- Added per-request RAOP delivery and input starvation counters to the standard
  log when the output closes. The AirPlay 1 buffer switch controls both the
  initial lead and the ongoing adjustments.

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
