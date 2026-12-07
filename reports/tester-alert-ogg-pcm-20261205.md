# Tester: alert OGG PCM analysis 2026-12-05 (read-only, PC only)
Asset: SERVER_NOT_CONNECTED ("Không thể kết nối đến dịch vụ, vui lòng thử lại sau", application.cc:502/510) -> MAIN_EVENT_ERROR -> Alert(ERROR, msg, "cancel", Lang::Sounds::OGG_EXCLAMATION) (application.cc:~244) -> main/assets/common/exclamation.ogg (1663 B).
Decoder: PyAV (global python) at 48 kHz mono (libopus native; firmware decodes at 16 kHz, same content). Script: scratchpad/an.py
Header OpusHead (all 5 oggs): ch=1, input rate 16000, pre-skip 312, gain 0.
exclamation: dur 0.889 s, peak 24383 (74%), RMS 9454, clip 0, DC +10.8, dominant 136 Hz, spectral flatness ~0 (tonal, not noise), max sample step 832, start -1 / end -123 (no pop).
others (popup/low_battery/success/vibration): clip 0, peak 15.9k-24.7k, DC <15, flatness ~0.
Firmware path (read): Write(): int16 * (vol/100)^2*65536 -> int32 slot (data 32-bit, mono, slot LEFT, I2S 16 kHz). Vol 70 => x0.49: peak ~11.9k, RMS ~4.6k (of 16-bit scale, 1.0 = factor 65536 puts 16-bit sample in upper bits; note <1.0 attenuation puts it below full scale).
WAV: C:\Users\thmze\AppData\Local\Temp\claude\s\975923514974\scratchpad\alert_decoded.wav (48 kHz mono 16-bit, full-scale volume, not played).
Not verified: actual hardware output, DMA underrun, amp/wiring, 16k decode chain (libopus in firmware), subjective listening.
CONCLUSION: asset as noise source = REJECTED (clean, no clip, no DC/pop, tonal). Cause of rè remains OPEN (underrun/slot/volume/hardware untested).
