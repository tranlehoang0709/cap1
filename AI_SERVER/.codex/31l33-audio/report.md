# 31L.33 — SOURCE/BUILD READY, CHƯA NGHIỆM THU AUDIO

**Cập nhật sau duyệt: bản thường đã flash, AI đã reload, FULL_SYSTEM_READY — xem [deployment-ready.md](deployment-ready.md). Không sử dụng profile UDP; phần bên dưới là báo cáo source trước triển khai.**

V9 chính thức `E:/learn/AI_Project/cap1`. Không sửa nghiệp vụ, BE/FE, model, volume, sample rate, kích thước audio queue hoặc timeout tác vụ. Không flash/restart trong đợt này; runtime đang chạy vẫn là31L.32. Không commit/push. Chưa tuyên bố hết rè, hết lag/STT sai, hết panic hoặc PASS30lượt.

## Những nguyên nhân đã xác minh

### 1. BOOT bỏ qua active-audio WiFi policy

`HandleActivationDoneEvent` đưa kết nối persistent về LOW_POWER/MAX_MODEM. Wake-word path có bước PERFORMANCE, BOOT trên socket đã mở thì không đi qua `ContinueOpenAudioChannel` và bỏ qua bước đó.

UART thật xác nhận21:51:58 PERFORMANCE rồi ngay lập tức LOW_POWER; không có lần chuyển PERFORMANCE tiếp theo trong bốn lượt21:59–22:01. Do đó các lượt BOOT đã chạy khi modem ở MAX_MODEM. Đây là sai khác điều phối có căn cứ, không phải suy đoán từ nhịp gửi trung bình.

Sửa tại `Application::SetListeningMode`: dùng đúng `Board::SetPowerSaveLevel(PERFORMANCE)` đã có cho active-audio ở mọi cách kích hoạt. Không tắt power-save/watchdog toàn cục; chính sách bootstrap/disconnect cũ còn nguyên. Chưa có A/B vật lý để lượng hóa tác động của sửa này lên tiếng rè/ACK.

### 2. BOOT chưa dùng pre-admission buffer như wake word

`StartListeningAudio` trước đây gửi listen.start rồi đợi Backend admission mới bật voice processing. Trong các lượt thật, ACK admission có thể đến sau khoảng0,2–0,9giây. Lời nói bắt đầu ngay sau BOOT có nguy cơ nằm trước thời điểm thu.

Sửa: bật thu và giữ trong `lan_pending_audio_` có sẵn trước admission, như wake-word path. Giữ nguyên giới hạn queue40packet; overflow vẫn hủy lượt và yêu cầu thử lại. Chỉ gửi audio qua WebSocket sau ACK admission đúng turn; không bypass authentication/quota/admission.

`EnableVoiceProcessing(true)` còn đặt warmup120ms mỗi lần gọi, gồm cả khi ACK tới lúc đã thu prebuffer. Trong LAN, enable đã active nay idempotent; mic đang được cấp input thì không đặt lại warmup. Không thay thời gian warmup cho mic đang tắt hoặc các board không dùng LAN. Hiệu quả về âm tiết đầu cần WAV mic thật sau flash.

### 3. Hai endpoint cùng kết thúc một lượt thu

Local LAN factory dùng `end_on_silence=True` dựa trên RMS, đồng thời firmware đã có AFE/VAD và listen.stop. Khi hai bộ phân đoạn không đồng ý, Server đóng input trước; binary tới sau bị `not orch.accepting_input` bỏ qua, rồi listen.stop bị ghi ignored.

Bằng chứng thật:

- Lượt a7eb…: UART báo sent139packet; WAV vào STT có133×960sample. Gateway forward listen.stop lúc22:00:22,698; Server ghi ignored lúc22:00:22,847 vì đã processing trước đó.
- Lượt b4c0…: UART báo sent59packet; WAV vào STT có50×960sample. listen.stop cũng đến sau boundary Server.
- Lượt f965…: Server bắt đầu STT lúc22:00:52,205 trong khi UART vẫn còn Listening/VAD transitions trước khi chuyển Speaking.

Đây chứng minh sai khác ranh giới và việc không giữ toàn bộ lượt framed, **không chứng minh riêng từng từ STT sai là do những frame cuối bị bỏ**. Phần thiếu có thể gồm cả im lặng; cần PCM trước AFE và đối chiếu lời nói thật.

Sửa đúng factory chỉ dùng cho `/ws/robot` LAN: `end_on_silence=False`, dùng listen.stop đã kiểm tra session/turn. Không sửa TurnDetector dùng chung, không thay min_silence2000ms, deadline tác vụ, giới hạn byte/frame, STT VAD hoặc model. Input sai/quá giới hạn vẫn đi qua error/recovery hiện có. Không xây endpoint engine mới.

## Trường hợp phát59/nhận54 và ACK muộn

Trace31L.32 đã xác nhận:

- Server gửi59frame, ESP32 phát failed với received54; sau đó còn tiếp tục lượt khác trên cùng WebSocket.
- Lượt42frame: Server timeout22:00:09,219; ESP32 mới báo played42 lúc22:00:09,751 và complete22:00:10,160.
- Nhịp Server trung bình gần60ms không đủ để suy ra nhịp nhận/phát ESP32 đúng.

Chưa có telemetry lịch sử để phân biệt chắc chắn decode queue reject, I2S write failure hoặc state/guard discard. **Chưa kết luận5frame đã mất trên mạng.** WebSocket/TCP có thứ tự, nhưng callback/state/queue của ứng dụng vẫn có thể bỏ dữ liệu.

Đã thêm diagnostic có phạm vi:

- Index callback binary tại ingress, countignored; ghi rõ reject do device_state/playback_guard/decode_queue. Chỉ ghi tối đa8warning state/guard mỗi lượt; không flood normal frame.
- Tại stop: expected/wire/ignored. Tại terminal: cumulative encode_drop/send_drop/decode_reject/decode queue peak.
- Bản thường ghi lỗi `OutputDataChecked` với playback_id/samples và đo thời gian Write riêng, trước callback/queue lock; không lẫn với thời gian chờ mutex.
- Server lưu khoảng gửi từng frame, p95/max/mean trong diagnostic cuối lượt/abort. Dùng mảng float có giới hạn theo cap100000frame của protocol; không tăng audio buffer, không log I/O mỗi frame.
- Giữ identity checks, failed/late ACK recovery, Hello AIVA và BOOT. Không tăng ACK timeout để che việc phát chậm.

Những diagnostic này cho phép xác định nhánh gây54/59 sau flash, chưa phải bằng chứng nhánh nào đã xảy ra trong lượt cũ. Index ingress là thứ tự callback nhận; protocol1 không có sequence ID riêng của Server trong binary, nên không coi chỉ số đó là bằng chứng tuyệt đối về mọi loại mất dữ liệu trước callback.

## Đối chứng firmware trước tối ưu

Đã tìm đúng ELF khớp firmware backup trước31L.29: `build-ag02-functional-20261203/xiaozhi.elf`, SHA256 `6d65c1ca593be41a86da92637e3d957a94dfaabb14cfcf4549927d695541260a`.

Cùng ESP-IDF6.0.3, CPU240MHz, wake command cũhello. Không có bằng chứng về một lần đổi SDK/CPU rate gây hồi quy. Sáu section mã máy Read/Write/InputData/OutputData của codec cũ và bản mới có hash giống nhau (`stable-dsp-sections.json`). Đây chỉ là code body của các hàm đó, không phải chứng minh mọi relocation/runtime value hay dạng sóng loa đều giống nhau.

Không có recording âm học chuẩn cùng câu nói trước tối ưu, nên chưa tự gán nhãn “phiên cuối ổn định đã chứng minh” cho một Git commit. Các bản backup vẫn giữ nguyên; không rollback toàn bộV9. Các thay đổi điều phối BOOT, admission, endpoint được cô lập thay vì sửa DSP/volume tùy tiện.

## A/B STT thật trên WAV nguyên lượt

`stt-ab.json`: cùng model/config/beam/language/VAD, so trước và sau word_timestamps/hallucination_silence_threshold31L.28. Bốn WAV thật được giữ nguyên, không cắt từ bản ghi dài:

| Turn | Dài | Kết quả cả hai profile | clipping |
|---|---:|---|---:|
|af81…|5,94s|Tạo lời thọc thức anh ngày mai trừ 8h sáng đến 9h sáng.|0%|
|a7eb…|7,98s|Tạo lịch học tiếng Anh ngày mai từ1giờ chiều đến2giờ chiều.|0%|
|b4c0…|3,00s|Sẵn nhạc!|0%|
|f965…|3,54s|Sạc nhau!|0,0053%|

Hai profile cho transcript giống nhau4/4. Không có căn cứ bỏ alignment hoặc tăng ngưỡng no_speech/energy; giữ nguyên sửa chống hallucination và model. Chưa có lời nói chuẩn độc lập của các câu ngắn cũ để tính WER. Latency ghi trong JSON là probe trên cùng model load, thứ tự profile đảo theo case, không phải benchmark tổng quát hoặc latency thiết bị.

Lần script xuất console gặp encoding Windows sau khi đã lưu JSON đầy đủ; không chạy lại model để giả tạo kết quả. ArtifactJSON là dữ liệu chính.

## PCM mic trước AFE

Tái sử dụng `AudioDebugger` và `scripts/audio_debug_server.py` đã có. Profile riêng `config.audio-capture.json` bật tap ngay sau I2S→PCM16, trước AFE/Opus; chỉ gửi khi người dùng kích hoạt thu, không gửi audio Idle. Gửi UDP nonblocking tới PC LAN192.168.0.104:8000; không đổi WebSocket endpoint. Không chặn input nếu capture không ghi kịp.

Trong AIVA diagnostic build, header16byte mang magicAIVA/sequence/rate/sample count; không thay audio WebSocket. Recorder giữ nguyên từng byte PCM, ghi sequence gaps/timestamp/offset cùng WAV để không nhận nhầm một capture UDP mất packet là lỗi micro. Legacy debugger raw PCM còn được hỗ trợ cho board khác. Dùng peer filter sau khi xác minh IP ESP32 từ log boot.

Lệnh recorder (chỉ chạy khi được duyệt flash profile capture; thư mục output phải tồn tại):

```powershell
E:/learn/AI_Project/cap1/AI_SERVER/.venv/Scripts/python.exe E:/learn/AI_Project/cap1/xiaozhi-esp32/scripts/audio_debug_server.py --bind 192.168.0.104 --channels 1 --seconds 1200 --output "C:/Users/troc/AppData/Local/AIVA-IoT/audio-acceptance/31l33/mic-pre-afe.wav" --peer <IP_ESP32_DA_XAC_MINH>
```

Đây là collector chẩn đoán UDP8000 có sẵn, không phải AI/Backend server phụ và không xung đột CloudTCP8000. Chưa mở firewall rule hoặc khởi động collector. Capture tap có thể thêm tải mạng; vì vậy chỉ dùng ngắn để đối chiếu với WAV Server, sau đó bản thường tắt tap cho nghiệm thu âm thanh30lượt. Chưa có PCM mic thực tế mới; không thay bằng WAV giả.

## Source/build/test

- Bản thường `xiaozhi-31l33.bin`: **3.434.912byte**, SHA256 `3a65064714394a8cdf1287cac8e7de88192f90250e094446f499fbfd57c028b2`.
- Bản capture `xiaozhi-31l33-capture.bin`: **3.436.208byte**, SHA256 `4cb1d40627c623407b58731086b06a0f229057e9c463c079a299d4e44ea6ea65`.
- Cả hai full build PASS. Bản thường được build incremental cuối để tinh chỉnh riêng log lỗi/timing I2S; bản capture trước bước log cuối đó nhưng có cùng fix WiFi/prebuffer/warmup. Không lấy timing tổng của bản capture làm thời gian Write I2S riêng.
- Assets SHA256 vẫn `f20e69ea026c3fc2acfacf2c0329f40c7ec39ad54ab9d7e2e2a135d739c6729b`; không cần nạp lại. Cấu hình build cuối đã về LAN thường, AudioDebugger OFF; Hello AIVA/heartbeat còn nguyên.
-22targeted Python tests PASS về boundary, factory, playback/recovery/telemetry;3capture framing tests PASS. Đây là unit/regression, không phải audio E2E. Không full regression, không chạy lại nghiệp vụ.
- Source diff trước/sau nằm `source.diff`, line count/hash trong `changes.json`; không gộp những thay đổi31L.32 hoặc của người khác. Không sửa STT production trong33, chỉ A/B.

## Trạng thái và bước cần duyệt

**READY_FOR_FLASH — chưa ACCEPTED.** Source Server33 chưa reload; thiết bị vẫn chạy31L.32. Không dùng kết quả test giả ACK hoặc packet framing để tính PASS thiết bị.

Cần duyệt nạp application theo hai bước: capture profile ngắn để lấy PCM mic thật, rồi bản thường để bỏ tap và nghiệm thu ít nhất30lượt. Mỗi lần backup application hiện tại, xác minh partition/OTA và hash vùng ngoài app; giữ NVS/assets/WiFi/credential/endpoint. Đồng bộ source AI33 qua launcher chính thức trước các lượt nghiệm thu, không restart BE/FE hoặc đổi model.

Sau flash mới hoàn tất A/B WiFi/BOOT capture, frame loss/I2S/ACK và30lượt thật. Các phần chưa đạt: nguyên nhân cuối cùng của54/59, waveform loa/rè, WER câu ngắn, p95 thực tế sau sửa, không panic/reboot qua30lượt. Không chốt PASS hoặc tăng buffer/timeout nếu chưa có bằng chứng.
