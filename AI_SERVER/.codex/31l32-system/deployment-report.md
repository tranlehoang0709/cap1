# 31L.32 — FULL_SYSTEM_READY

Đã nạp source và application được duyệt; sẵn sàng để người dùng nghiệm thu thực tế. **Không phải tuyên bố đã hết rè, hết panic hoặc PASS toàn bộ nghiệp vụ.**

## Runtime chính thức

Workspace `E:/learn/AI_Project/cap1`, branch `tichhopv9`, HEAD `32e0f084` cùng working changes 31L.32. Đã dùng `run.bat stop/start` cũ; MySQL/Tailscale không bị dừng. AI được reload tiếp để nạp capture cuối cùng. Không model/Frontend/schema/endpoint/credential change; không commit/push.

| Thành phần | Cổng | PID | Kiểm chứng |
|---|---:|---:|---|
| MySQL | 3306 | 5824 | aiva_iot, 37 bảng; transaction READ ONLY |
| Backend | 3000 | 18840 | /health 200; process cap1, JS build chứa metadata mới |
| Frontend | 3100 | 4840 | /login 200; process cap1; không sửa source |
| Cloud | 8000 | 5988 | HTTPS health 200, runtime cloud; TLS kiểm tra đúng certificate/IP LAN 192.168.0.104 |
| Gemma | 8001 | 3776 | Binary llama.cpp chính thức hiện có; alias giữ nguyên, context16384, np1 |
| Local AI | 8002 | 3256 | /ready 200; VOICE, STT, TTS và llm_generation READY; launcher cap1 |
| Gateway | 8081 | 10412 | Process cap1; OTA200, authenticated physical WebSocket |

Không kết luận chỉ từ listener: `runtime-processes.json` ghi executable/launcher/source path và thời điểm chạy; `runtime-final.json` ghi hash/mtime source và Backend JS, HTTP/readiness/TLS. Backend/Local/Cloud khởi động sau các source liên quan. MySQL và llama.cpp là executable cài sẵn ngoài repo, không phải worktree V7.

Cloud certificate hiện có SAN cho IP LAN, không có 127.0.0.1. Vì vậy kiểm tra qua `https://192.168.0.104:8000/health`, pin certificate chính thức làm trust anchor và giữ hostname/expiry verification; không dùng verify=False hoặc sửa certificate.

## Firmware

- Application-only flash **PASS**, active ota_0 tại **0x20000**, capacity0x3f0000.
- Binary 3.433.712 byte, SHA256 `50a14d3b744049e2f531eca1d4c20056b3fec294e99ef8c3c12317ea500b57e3`.
- Firmware cũ được backup trước khi ghi tại `C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l32-20261211-214528/ota_0.bin`.
- So khớp partition table thật và build; verify flash bằng digest. Hash mọi vùng ngoài application trước/sau ghi không đổi: `0x0..0x1ffff` và `0x410000..0xffffff`. Giữ assets, NVS, otadata, bootloader, WiFi, credential và endpoint. Không erase-all.
- UART đang báo Running partition ota_0 và uptime tiếp tục tăng. Không reset thêm để lấy lại boot log đã đi qua; bằng chứng image là flash verify/partition, không suy từ số phiên bản hiển thị.

Lần thử đầu COM3 bận nên chưa flash; đã xác định đúng hai process của observer cũ, dừng bằng stop flag hiện có, rồi backup/flash thành công. Capture mới được bật lại, không bỏ qua kiểm tra COM/partition.

## Xiaozhi

- Owner **2**, device **3**, pairing approved, connection online trong MySQL; không thay credential.
- Session_ref vật lý mới **26d034865bd4e0ab**, authenticated handshake và reminder admission ready.
- Preflight ghi nhận **19 heartbeat accepted** trong cùng session; không có disconnect sau admission tại thời điểm chốt. Cadence quan sát khoảng15–16giây.
- MySQL `last_seen_at` còn mới (8giây tại snapshot); dùng dateStrings để tránh Node tự diễn giải UTC thành local. Bảng telemetry không có dòng mới khi thiết bị không gửi telemetry payload; không nhầm điều đó là heartbeat thất bại.
- Không giả lập BOOT/Hello AIVA, lời nói, confirmation hoặc mutation. Các nút/wake word/chất lượng âm thanh sẽ do người dùng nghiệm thu.

## Metadata Backend đã duyệt

`createConflictSnapshot` bổ sung `conflicts`: event_id, occurrence_id, title, starts_at, ends_at, timezone và khoảng occurrence đề xuất tương ứng. Dùng chính `overlappingOccurrences` đã có, giữ nguyên hits/fingerprint/count/ratio, owner query và execution/confirmation. Không DB migration hoặc thay đổi nghiệp vụ.

AI xác thực các interval metadata trước khi đọc tên/giờ, dùng cho cả lịch đơn và chuỗi; metadata sai/thiếu không bỏ conflict gate. Đọc lại xung đột lịch lặp chạy Backend check hiện có, không sinh recurrence engine tại AI. Lịch đơn còn fallback bằng Calendar read API cho tương thích Backend cũ.

## Kiểm thử/build

- Baseline trước bước triển khai: **126 PASS, 3 safety XFAIL**, không chạy full regression lại.
- Metadata Backend: **40/40 PASS** ở ba suite liên quan (đơn/lặp/override/cancel, fingerprint cũ, workflow liên quan); Nest build PASS.
- AI metadata/pending/cancel: **34 PASS**.
- Playback/frame timing sau instrument capture: **29 PASS**.
- Heartbeat capture/LAN stability liên quan: **32 PASS**.
- Các tập có giao nhau, **không cộng thành tổng test duy nhất**. Ba safety XFAIL text-only vẫn giữ nguyên, không tuyên bố giải quyết bằng patch này.
- Firmware full ESP-IDF build đã PASS trước khi duyệt flash; không sửa application sau build, binary triển khai đúng hash đã duyệt. Không đổi assets.

Diff gồm source trước/sau tại `source.diff`; `changes.json` ghi số dòng/hash. Backend proposal diff lịch sử nay đã được duyệt và áp dụng trong source; không còn blocker chờ duyệt Backend.

## Capture và lệnh theo dõi

UART PID **7320**, mở COM3 chỉ đọc không DTR/RTS reset, đã đối chiếu process và file cập nhật thật. Capture bốn giờ từ **21:46:54 ngày11/12/2026** đến khoảng **01:46:54 ngày12/12/2026** (UTC+7), log10MB×4file.

```powershell
Get-Content -LiteralPath 'E:/learn/AI_Project/cap1/AI_SERVER/logs/ai_server.log' -Tail 30 -Wait
Get-Content -LiteralPath 'C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l32-20261211-214528/uart-live.log' -Tail 30 -Wait
Get-Content -LiteralPath 'C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn.jsonl' -Tail 10 -Wait
```

Business capture giữ scope đúng device_ref `4e07408562bedb8b`: WAV nguyên lượt/STT, request diagnostics/Gemma/tool arguments/validation, pending result, pre-TTS và playback ACK; thêm `calendar.conflict` ghi metadata đã xác minh. File50MB,5backup; không có stop-capture flag.

Audio timing có count/min/max/mean khoảng gửi frame ở cuối lượt hoặc abort, dùng counter có kích thước cố định, **không ghi I/O từng frame**. Heartbeat accepted/deferred và WebSocket close/reason trong structured log; UART ghi trạng thái queue/drain, panic/reset và mic/wake telemetry có sẵn. Không bật MySQL general query log; khi người dùng thử nghiệp vụ sẽ đối chiếu receipt và SQL READ ONLY theo từng lượt. Capture diagnostics không đồng nghĩa raw SSE/PCM đầu ra ESP hoặc từng SQL statement đều đã được ghi.

## Phạm vi nghiệm thu tiếp

Người dùng có thể bắt đầu Website/Xiaozhi ngay và báo “đã nói” sau lượt cần kiểm tra. Kiểm tra âm thanh ngắn/dài, ngắt phát/BOOT/Hello AIVA, nhiều lượt cùng socket; Calendar conflict details, sửa giờ nhiều lần, hủy/chuyển chức năng và confirmation; Planning summary/detail. Mọi thông báo mutation phải đối chiếu receipt/readback thật.

Panic gốc vẫn chưa được chứng minh đã hết; firmware chỉ sửa overhead/cadence có căn cứ, không tắt power-save/watchdog. Chưa chốt A/B âm học hoặc độ ổn định dài hạn trước khi người dùng nghiệm thu. Không tự tạo/sửa/xóa dữ liệu hoặc xác nhận thay người dùng trong giai đoạn nghiệm thu này.
