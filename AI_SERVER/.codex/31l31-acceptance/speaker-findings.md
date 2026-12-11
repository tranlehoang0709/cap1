# Speaker crackle clarification

User clarified that the audible crackle is in Xiaozhi's speaker output, not an assertion that the input recording is distorted. Microphone clipping analysis cannot establish the cause of speaker-output distortion.

Read-only source/log review: active local TTS uses Piper 22050 Hz -> Opus mono 16000 Hz/60 ms -> ESP decoder/resampler -> hardware output 24000 Hz/32-bit I2S -> external amplifier/speaker. The separate cloud WAV adapter's 24000 Hz source validation is not the local Piper source rate. No rates or configuration were changed.

UART contains completed playbacks with queue_idle=1 and output_drained=1, and also one failed playback at 19:24:48. A completion ACK proves the guarded transfer/drain, not perceptual fidelity. No contemporaneous power waveform, amplifier output measurement, known-good speaker comparison or exact saved outgoing audio from those historical turns is available. Current runtime volume was not independently queried; the source default 70 must not be presented as the current saved value.

Created one fresh offline diagnostic using the actual installed Piper model and existing LocalTTSAdapter/PCMOpusFrames/libopus, with the unchanged configuration. No Gemma, Backend, device or database call and no audio sent to Xiaozhi. This is a new reference synthesis, not the captured original problematic reply and not device E2E acceptance.

Text: “Bạn hãy xác nhận hoặc hủy yêu cầu đang chờ trước.” Source WAV: speaker-piper-source.wav (22050 Hz, 52736 samples, RMS 6194.88, peak 32767, 0.0019% endpoint samples). Transport round-trip WAV: speaker-opus-decoded.wav (16000 Hz, 38400 samples, RMS 6057.06, peak 32017, no endpoint samples). These metrics do not establish that either file sounds clean; user listening comparison is needed.

Compare both files on a known-good PC playback device. If both sound clean while Xiaozhi crackles, focus on the ESP decoder/output, I2S framing, saved output level, amplifier supply/wiring and speaker; this does not alone prove the hardware is broken. If only round-trip audio is distorted, inspect conversion/codec path; if the source itself is distorted, inspect synthesis output first. Do not change microphone gain based on speaker noise. No volume change, firmware edit/flash or service restart was performed in this investigation.
