# Supervisor audio baseline review 2026-12-05 (READ-ONLY, tach khoi TLS)

## 1. Baseline phan cung cu
- f:\codecapstone\testwwifiblt (PlatformIO, ESP-IDF, COM4, main/main.c 512 dong): chi co Wi-Fi scan va BLE; KHONG co I2S/INMP441/MAX98357A/TFT.
- Khong tim thay source test audio cu trong tichhopv5, testwwifiblt, aiva-main, cap1-phase2, localai, tichhopv1 (cac ket qua grep chi la AI_SERVER catalog.py va script build). Git log --all khong co commit i2s/inmp/max98/hwtest.
- Baseline duy nhat la tai lieu: main/boards/custom/esp32-s3-n16r8/README.md:12-16,34-40 va docs/hardware-xiaozhi-s3.md:24-32 (pin "Cho xac nhan").
- README.md:37-38 ghi ro bai test standalone dung "16-bit wire slot"; Xiaozhi dung 32-bit slot. Thong so khac cua bai test cu (rate, DMA, volume) KHONG co tai lieu.

## 2. Cu vs moi
| Muc | Baseline (tai lieu) | Xiaozhi hien tai |
|---|---|---|
| GPIO mic WS/SCK/SD | 4/5/6 | config.h:8-10 giong |
| GPIO loa DIN/BCLK/LRC | 7/15/16 | config.h:11-13 giong |
| MAX98357A SD/GAIN | SD->3V3 (luon bat), GAIN khong ghi | khong dieu khien SD/GAIN bang GPIO |
| RX | L/R=GND, trai | I2S1, 32-bit, slot LEFT, shift 16 (board.cc:204-208) |
| TX slot | 16-bit wire | 32-bit data, MONO, LEFT (no_audio_codec.cc:217-221) |
| Sample rate | khong ro | RX/TX 16000 (config.h:6-7) |
| Asset alert | - | exclamation/popup/success/vibration.ogg: Opus mono 16000 Hz -> KHONG resample |
| DMA | khong ro | 6 desc x 240 frame (audio_codec.h:15-16) ~90 ms; auto_clear_after_cb=true (no_audio_codec.cc:201) |
| Clock | khong ro | I2S_CLK_SRC_DEFAULT (PLL) |
| Volume | khong ro | mac dinh 70, doc NVS "output_volume" (audio_codec.cc:35, audio_codec.h:67); he so (v/100)^2*65536 |
| ISR | - | CONFIG_I2S_ISR_IRAM_SAFE=y (sdkconfig:2070); PSRAM malloc, 80 MHz |

## 3. Gia thuyet ve tieng re
- OPEN (nghi nhat): DMA underrun khi phat alert trung luc TLS/Wi-Fi ban CPU. Hang doi chi ~90 ms; neu task decode bi tre, auto_clear chen 0 -> nghe re/ngat quang. Chua co log cua lan phat alert de xac nhan.
- OPEN: khac 16-bit vs 32-bit slot va MONO/LEFT (README.md:37-38; no_audio_codec.cc:218-221). MAX98357A ho tro 32-bit; chua kiem duoc ESP32-S3 dat gi vao slot phai.
- OPEN: pop/re khi bat/tat kenh TX (EnableOutput no_audio_codec.cc:331-348) trong khi SD noi cung 3V3.
- OPEN: volume NVS. Voi 70 dinh khoang 1.05e9 < INT32_MAX, khong clip; 100 thi cham bao hoa. Chua doc NVS.
- REJECTED: lech sample rate/resample (asset 16k = TX 16k); lech GPIO (khop README).
- flash4-boot-serial.log: khong co I2S error/underrun; output enable true 19018 ms, false 36018 ms; khong thay log Alert/phat alert. Mic: peak 19681, clips=0. Boot2 nam trong thu muc TLS, khong mo.

## 4. Phep thu de xuat
Khong can flash: giai ma exclamation.ogg ra PCM (python -I, opuslib/ffmpeg) do dinh/RMS; nghe tren PC; doi chieu pin va gia tri SD/GAIN tren mach (nhin bang mat).
Can flash (Manager xin duyet): (a) them log underrun/thoi gian giua cac Write; (b) phat alert khi khong co TLS (offline) de so sanh; (c) volume 50; (d) thu TX 16-bit wire; (e) tang dma_desc_num.

## Ket luan
Chua co source baseline audio, chi co tai lieu. Khac biet da ghi nhan: 32-bit vs 16-bit wire slot. Nghi nhat: underrun luc TLS chay dong thoi. Chua ket luan duoc vi thieu log cua lan phat alert.
