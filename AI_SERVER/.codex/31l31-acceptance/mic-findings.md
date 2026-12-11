# Audio crackle investigation — read-only, 11 December 2026

User reports microphone sounds noisy/crackly. No audio gain, firmware, models, STT/TTS, endpoint or business code was changed. No reset or new inference was performed. This is a diagnostic finding, not the final system acceptance matrix.

Analyzed six complete original physical-device WAV turns from session 230cbed532895717, captured 19:22–19:24 UTC+7. PCM16 mono 16000 Hz, durations 4.50–11.82 s. RMS 2884–3219; small DC offsets (-25.5 to 49.4); full-scale sample fraction 0–0.00271%. This last metric counts samples reaching the numerical endpoint, not necessarily audible sustained clipping. Opus reconstruction can also produce endpoint peaks.

UART analysis found 77 samples flagged as clipping at the actual shift14 conversion across 62 sampled raw-I2S reporting windows. The alternate clip_if_shift12 values are hypothetical and must not be attributed to the active firmware. There is therefore some actual input-stage clipping evidence, but no basis to claim it is the dominant audible defect or that the microphone hardware is broken. No controlled silent-room input or oscilloscope/supply trace was captured for this investigation.

Source: no_audio_codec.cc:232–255 reads signed 32-bit I2S, shifts by the configured amount, then saturates to PCM16. The AIVA board constructs this codec with shift14, input 16 kHz; microphone WS=GPIO4, BCLK=GPIO5, DIN=GPIO6. These settings were retained. Exact microphone module, physical L/R strap, power quality, cable shielding and wiring still require hardware identification/inspection; board labels alone do not verify them.

Captured WAV is the Server's decoded STT input, not an untouched raw I2S recording. It cannot isolate analog microphone noise, digital alignment, AFE/Opus processing and acoustic speaker feedback by itself. Raw I2S telemetry is statistical, not a saved raw PCM stream. Do not equate successful STT or an ACK with acceptable sound quality.

Next discriminating observation: ask whether crackle is heard in Xiaozhi's synthesized speaker output, or in the user's recorded voice when playing the full input WAV on another known-good playback device. If only the speaker output is distorted, microphone clipping is not sufficient evidence of the cause; inspect the TTS/decoder/I2S TX/amplifier/speaker path instead. If the original input WAV itself is distorted, then test microphone capture in controlled conditions, preserving short-word recognition and without changing gain/model until evidence identifies the failing layer.

Numeric evidence: mic-analysis.json. No hardware/software root cause is concluded yet.
