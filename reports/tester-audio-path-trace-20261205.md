# Trace duong phat local alert + mo phong so hoc (read-only, 2026-12-05)

Pham vi: chi doc source/log tren PC; khong COM4, khong build/flash, khong sua source. IDF doc tu F:/ngonnguvisual/v6.0.2/esp-idf (doc, khong sua).
Script/output: C:\Users\thmze\AppData\Local\Temp\claude\s\975923514974\scratchpad (sim.py, ev.py, out_vol70_top16.wav, out_vol70_i32.wav).

## 1. Duong phat (file:dong, source xiaozhi-esp32/main)
- application.cc:1065-1075 Alert(): log -> display->SetStatus/SetEmotion/SetChatMessage (LVGL lock) -> audio_service_.PlaySound(sound) (dong 1073). Sound khoi dong: application.cc:483-486 Schedule(PlaySound(OGG_SUCCESS)).
- audio_service.cc:748-769 PlaySound: neu !output_enabled -> restart timer 1 s + codec_->EnableOutput(true) (dong 749-753) NGAY trong task goi; OggDemuxer tach packet -> PushPacketToDecodeQueue(wait=true) (765). Queue giai ma toi da 20 (1200/60, audio_service.h:42); playback queue toi da 2 (h:41).
- ogg_demuxer.cc:295-353: sample_rate lay tu OpusHead input_rate, frame_duration tu TOC; KHONG xu ly pre-skip (grep pre_skip: khong co) -> 15 goi x 960 mau = 14400 mau (900 ms) duoc phat, ke ca 312 mau pre-roll.
- audio_service.cc:160-164 opus_codec task prio 2, stack 24 KB, khong pin core. Decode: dong 393-449: SetDecodeSampleRate (reopen decoder neu rate/duration doi; khoi tao 16000/60 ms, dong 59-66) -> esp_opus_dec_decode; resampler CHI dung khi decoder_rate != codec output rate (420) => asset 16 kHz = output 16 kHz: KHONG resample.
- audio_service.cc:138-142 audio_output task prio 4 (khong pin), stack 4 KB: AudioOutputTask 314-349: pop playback queue -> EnableOutput neu can -> codec_->OutputData(pcm) -> cap nhat last_output_time_ (348) SAU khi ghi.
- no_audio_codec.cc:260-295 Write(): vector<int32> buffer(samples) (malloc moi lan, 3840 B/60 ms); volume_factor = (int32)(pow(vol/100,2)*65536) (266); temp=int64(s16)*factor, saturate int32 (268-276); i2s_channel_write(..., portMAX_DELAY) (283 khi DRAIN_PROOF=y, sdkconfig:969). Khong shift: mau int32 = s16*factor (~ s16<<15 o vol 70), tuc nam o bit cao (left-justified 32-bit).
- Codec: no_audio_codec.cc:189-258 (board config esp32-s3-n16r8: NoAudioCodecSimplex, spk slot LEFT, 32-bit data, slot AUTO, MONO, bit_shift=true, MCLK x256, DMA 6x240 (audio_codec.h:15-16 => 15 ms/desc, ring 90 ms), auto_clear_after_cb=true, before=false (dong 201-202). Volume mac dinh 70 (audio_codec.h:67); NVS co the ghi de - log khong in "Set output volume" nen KHONG xac minh duoc gia tri that.
- Chu ky ghi: 1 Write = 960 mau = 60 ms = 4 descriptor; ring 90 ms => chi con ~30 ms du phong giua cac write. FREERTOS_HZ=100 (sdkconfig:3044, tick 10 ms) = 6 tick/60 ms: lap lich do phan giai 10 ms; khong thay underrun log nhung ESP_LOG cua i2s underrun khong ton tai (underrun TX duoc che boi auto_clear => im lang, khong log).
- I2S_ISR_IRAM_SAFE=y (sdkconfig:2070), SPI_MASTER_ISR_IN_IRAM=y (2118), SPIRAM OCT 80M, USE_MALLOC=y, MALLOC_ALWAYSINTERNAL=2048 (2580-2582): vector 3840 B va PCM task->pcm (>2048 B) cap phat o PSRAM; DMA descriptor/buffer I2S o internal. WiFi task pinned core 0 (2848), audio_input pinned core 0 prio 8 (audio_service.cc:131-135), main task core 0 (2735); LVGL/TFT: SPI 2 MHz (config.h DISPLAY_SPI_CLOCK_HZ) => 1 man 240x320x16 = 153.6 KB = ~614 ms/flush.
- Tat output: audio_service.cc:816-834 CheckAndUpdateAudioPowerState: tat khi now-last_output_time_ > AUDIO_POWER_TIMEOUT_MS=15000 (audio_service.h:47), tick moi 1000 ms (h:48). Khong co chuc nang "tat khi queue rong". last_output_time_ khong khoi tao (epoch=0=boot) nhung duoc dat sau lan ghi dau (348).
- Nguon 16 s: enable 389467 -> disable 405467 = 16.000 s = 15 s timeout + luong tu tick 1 s (tick o 390467..405467; last_output_time_ nam trong [389467,390467)). Asset 0.89 s => ~15 s CON LAI la TX bat KHONG co du lieu. Giai thich kha khop code (confirmed bang so hoc thoi gian, khong can gia thuyet).
- Khoang cach Alert->enable: Alert log 388857, "Set output enable true" 389467 = 610 ms sau; Alert goi display (SetEmotion/SetChatMessage) truoc PlaySound. 610 ms ~ thoi gian flush toan man 2 MHz (614 ms): kha nang cao display lock/ SPI flush tri hoan PlaySound (suy luan tu so, chua do truc tiep). Khong anh huong dung/sai sound nhung tre am thanh ~0.6 s.
- auto_clear: IDF i2s_common.c:675-680 (DMA ISR): sau on_sent, memset(buf,0) khi auto_clear_after_cb; common.h:70 "I2S will always send zero automatically if no data" => khi het du lieu, DMA phat 0 (im lang), KHONG lap buffer cuoi (gia thuyet "lap buffer cuoi" REJECTED ve mat code, voi dieu kien ISR duoc phuc vu <90 ms; drain proof callback OnTxSent no_audio_codec.cc:38-47 la IRAM_ATTR nhung ham fence_.OnSent cua i2s tx drain header khong kiem tra duoc IRAM => OPEN, chi lien quan crash khi flash cache off, khong gay noise). Mono/slot: i2s_ll_tx_select_std_slot (esp_hal_i2s/esp32s3/include/hal/i2s_ll.h:669-671) "another inactive slot will transmit same data as enabled slot" => du lieu duoc phat tren ca L va R (khong co kenh im).

## 2. Mo phong (sim.py; khop code Write() 266-276: cung cong thuc int32 factor, int64 nhan, saturate; ve giai ma dung PyAV/ffmpeg-libopus, chi GAN DUNG esp_opus_dec)
exclamation.ogg: OpusHead ch=1 inrate 16000 pre-skip 312; 15 goi, TOC 0x58 (60 ms, code 0) = 900 ms; PyAV decode 14225 mau = 0.889 s (da tru pre-skip; firmware phat 14400 mau).
PCM peak 24363 (-2.5 dBFS), rms 9454, khong clip. Max |diff| mau 2424.
- vol 70: factor 32112; max|s*factor| = 782,344,656 = 0.364 FS int32; 0 mau saturate, 0 wrap (int64 truoc khi cat) => KHONG tran. top16 = s16*0.49 (corr 1.0 voi nguon).
- vol 100: factor 65536; peak 0.743 FS; 0 saturate. Toi da ly thuyet s16 (+/-32768)*65536 = INT32_MIN, khong vuot => cong thuc khong tran o moi volume 0-100.
- Dang song sau scale = ban sao nguon x0.49, khong meo/khong clip; 16-bit WAV: scratchpad\out_vol70_top16.wav; 32-bit WAV: scratchpad\out_vol70_i32.wav.
- I2S Philips: bit_shift=true (msb_shift) + left_align=true, data_bit 32/slot AUTO(=32), ws_width 32 (no_audio_codec.cc:148-159): MSB cua mau co dinh o bit cao, dung khuon dang Philips 32-bit. Khong suy doan phan cung MAX98357A (chua doc datasheet trong pham vi nay). So hoc: phan cuc tinh khong co dau hieu gay re.

## 3. Log #4/#5 (ev.py)
- Khong co dong decode/Opus/underrun/queue/I2S-error trong ca hai log (grep W/E chi co ili9341, WifiManager, mbedtls TLS fail, Display time). Khong the xac nhan thoi diem bat dau phat tu log (khong co log phat). Chi co moc enable/disable + Alert.
- Co 3 episode enable (flash4 19.0->36.0 s; flash5 19.1->36.1 s; flash5 389.5->405.5 s), ca 3 deu dai 16-17 s (= timeout, khong phai do dai asset). Episode dau (khoi dong, PlaySound OGG_SUCCESS, application.cc:485) khong co Alert truoc; episode 3 la Alert exclamation (application.cc:245 -> Alert 388857).
- Tuong quan mic (AudioSignal peak_raw/2^31, cua so 5 s): idle baseline output TAT: 0.06-0.145 FS (flash5 44.6-385 s). Trong khi output BAT: ep1 0.547,0.431,0.336,0.331 (flash5), ep flash4 0.601,0.375,0.452,0.427, ep3 (389.5-405.5, tai uptime 389 s, khong con transient khoi dong): 0.339,0.341,0.361,0.342. Sau khi tat: cua so ke tiep ep1 0.069, ep flash4 0.103, ep3 0.073 (cua so 410.3 chua moc tat sat dau cua so = 0.350 => khong ket luan duoc cho cua so do). rms thay doi khong dong nhat (flash5 ep1 563->607 khong giam). 
- Y nghia: trong khi TX bat nhung KHONG co du lieu (>=14 s), mic van thay xung dinh ~0.33-0.36 FS gap 3-5 lan baseline va bien mat khi tat TX, tai 3/3 episode (episode khoi dong co the bi lan voi transient mic/AFE). Khong the xac dinh nguon (am thanh loa, ghep dien BCLK/LRCLK/nguon, hay tieng pop khi enable) tu log. KHONG chung minh duoc "re" nghe tren loa; chi la bang chung gian tiep nguon nhieu tuong quan voi TX-enable.
- Cua so dau tien sau enable (16000 mau) rms 7750/8005, peak 0.55-0.60 FS: lon ~10x baseline, ca khi (ep dau) co the do phat OGG_SUCCESS (am thanh loa lot vao mic) hoac transient khoi dong INMP441; khong phan biet duoc.

## 4. Ket luan gia thuyet
- H1 "16 s bat do tai asset 0.89 s": REJECTED (do AUDIO_POWER_TIMEOUT_MS=15000 + tick 1 s, audio_service.h:47-48, .cc:816-834; khop 16.000 s).
- H2 "int32 scale tran/wrap/clip tai vol 70 (hoac 100)": REJECTED (so hoc ben tren; no_audio_codec.cc:266-276).
- H3 "DMA lap buffer cuoi khi het du lieu gay re keo dai": REJECTED theo code IDF (i2s_common.c:675-680 auto_clear_after_cb=true, no_audio_codec.cc:201-202); chua do thuc te => dieu kien: ISR kip phuc vu trong 90 ms.
- H4 "dung resample/Opus sai rate": REJECTED (asset 16k/60 ms = decoder khoi tao 16k/60 ms, khong resample; audio_service.cc:59-66,420).
- H5 "underrun/CPU contention (60 ms write, ring 90 ms, tick 10 ms, LVGL/WiFi core 0, vector 3.8 KB alloc PSRAM moi write, decode task prio 2)": OPEN. Khong co log underrun (auto_clear che -> im lang); khong co so lieu thoi gian giua cac Write. Do tre 610 ms Alert->enable ~ flush SPI 2 MHz la dau hieu display chiem thoi gian (OPEN, can do).
- H6 "nhieu mic/loa co lien quan TX enable ngay ca khi khong du lieu": OPEN (tuong quan 3/3, gian tiep).
- Tong: khong co bug so hoc/bo nho dem trong duong phat tinh duoc; nguon re neu co chua bi code-path giai thich. Khong de xuat doi gain/pinout.

## 5. Phep thu tiep theo
Khong can flash (PC):
1. Giai ma exclamation.ogg bang libopus 16k/60 ms thuan (khong pre-skip) + so voi WAV da tao de nghe re co nam trong nguon hay khong (nghe out_vol70_top16.wav tren PC; neu sach thi duong so/asset sach).
2. Doc datasheet/schematic MAX98357A (GAIN, SD_MODE, nguon) va doi chieu GPIO15/16/7 (khong doi pinout) - ngoai pham vi nay.
3. Phan tich logic tren host cua ham FIFO drain (i2s_tx_drain header) xem IRAM attr cho fence_.OnSent.
Can flash/thiet bi (chi liet ke):
a. Log them: thoi gian tung Write()/blocking tren i2s_channel_write, so lan queue playback rong, do tre PlaySound->first write, flush LVGL thoi gian.
b. Chay TX enable khong du lieu 16 s voi mic tat va nguoc lai de tach tuong quan mic<->TX (va do tren loa/oscilloscope).
c. Phat ton thu nghiem (sine/silence) qua Write() cung duong, so sanh voi exclamation.ogg.
d. Kiem tra ngat I2S TX EOF bi tre (counter on_sent) khi WiFi/TLS/TFT hoat dong.
e. Nghe thu ngay sau enable de loai tru pop do bat/tat clock.
