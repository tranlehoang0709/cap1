# Session Xiaozhi 26d034865bd4e0ab — ghi nhận nghiệm thu

Ngày11/12/2026, giờ Việt Nam UTC+7. Bốn lượt từ21:59:58 đến22:01:00; owner2/device3. Chỉ đọc capture, log và MySQL; không sửa code, restart, reset hoặc tạo dữ liệu. Đây là ghi nhận trung gian, không chốt nghiệm thu toàn hệ thống.

| STT lúc | Turn ref | Transcript nguyên văn | Đường xử lý và phản hồi |
|---|---|---|---|
|21:59:58|af81b3ddd438676c|Tạo lời thọc thức anh ngày mai trừ 8h sáng đến 9h sáng.|Required gọi reminder_update_proposal với period_text=ngày mai, query=Thức dậy, target_query=thời điểm hiện tại. Trả “Có nhiều nhắc nhở. Bạn hãy nêu rõ lịch cần thao tác.” Không tạo Calendar proposal. Transcript khó hiểu; chưa có lời nói chuẩn của người dùng để chấm word accuracy.|
|22:00:22|a7eb5a3d0da50aa6|Tạo lịch học tiếng Anh ngày mai từ 1 giờ chiều đến 2 giờ chiều.|Direct Calendar CREATE. Backend event.check_conflict:272ms, has_conflict=false, conflicts=[], total_occurrences=1. Trả “Lịch học tiếng Anh, ngày mai, từ 13 giờ đến 14 giờ. Bạn xác nhận lưu chứ?” Chỉ proposal chờ xác nhận, không phải mutation.|
|22:00:35|b4c0fabefcb8f152|Sẵn nhạc!|Required pending_response(kind=confirm,title=học tiếng Anh). Validator chuyển thành clarify vì transcript chưa đủ căn cứ cho confirmation. Trả “Bản nháp vẫn được giữ. Bạn muốn xác nhận, sửa thông tin hay hủy đề xuất?” Không lưu.|
|22:00:52|f9651679e5ac0890|Sạc nhau!|Required pending_response(kind=reject), validator accepted, workflow hủy draft. Trả “Đã hủy bản nháp. Dữ liệu đã lưu được giữ nguyên.” Không có căn cứ để khẳng định đây là ý muốn hủy thật của người dùng; transcript ngắn này cần đối chiếu WAV/lời nói thật nếu người dùng định nói xác nhận.|

## Âm thanh và recovery

| Turn | Server gửi | Nhịp gửi trung bình / max | ACK/ESP32 | Sau lỗi |
|---|---:|---|---|---|
|af81…|42 frame|60,206 /77,626ms|Server timeout lúc22:00:09,219 sau4,534giây chờ. UART báo played42 lúc22:00:09,751, complete22:00:10,160 — sau timeout. Terminal played=0 ở dòng complete là default field của event, không phải không phát.|Turn bị abort; lượt sau vẫn trên cùng socket/session.|
|a7eb…|72 frame|60,202 /93,416ms|progress rồi complete được Server nhận22:00:29,843; played_chunks=72.|Tiếp tục lượt kế tiếp.|
|b4c0…|59 frame|60,172 /78,170ms|ESP32 báo failed received54 lúc22:00:45,257; Server chấp nhận failed và hủy playback.|Lượt f965… được admission sau đó trên cùng session. Chưa đủ bằng chứng gán thiếu5frame cho mất gói mạng hay lỗi hardware.|
|f965…|39 frame|60,060 /63,743ms|progress rồi complete được Server chấp nhận22:01:00,539; played_chunks=39.|Session về LISTENING, heartbeat accepted tiếp tục.|

Có2lượt playback complete,1ACKtimeout/complete muộn,1failed với count thiếu. Đây là tình trạng kỹ thuật, không phải chấm chất lượng loa đã hết rè. Nhịp gửi trung bình gần60ms không loại trừ lỗi nhận/queue/decoder/I2S hoặc ACK phía thiết bị.

UART uptime tăng liên tục qua các lượt; không có Guru Meditation/panic/reset/Brownout/watchdog trong đoạn quan sát. Không có WebSocket disconnect/protocol_failed/internal_failed của session này; heartbeat Backend accepted sau lượt lỗi và lượt cuối. Vì vậy các lỗi playback vừa quan sát không phải bằng chứng ESP reboot. Recovery cùng kết nối đã có bằng chứng thiết bị thật, nhưng lỗi playback vẫn còn.

Trong capture, một số ACK ghi ack_state=unknown; structured log tương ứng là playback.progress được chấp nhận. Không tự coi nhãn diagnostic đó là ACK protocol không hợp lệ.

## Latency

| Turn | STT | Gemma inference | Hết câu nói → audio frame đầu | Hết câu nói → complete |
|---|---:|---:|---:|---:|
|af81…|720ms|2.479ms|4,781giây|Không complete trong hạn|
|a7eb…|446ms|Không gọi Gemma|1,600giây|7,710giây|
|b4c0…|316ms|1.022ms|2,636giây|Playback failed|
|f965…|334ms|815ms|2,179giây|8,337giây|

Orchestrator total_ms lần lượt19,189/16,864/14,212/12,521giây có cả giai đoạn thu âm; không nhầm chúng với thời gian chờ phản hồi sau khi người dùng nói xong. Native inference không có TTFT độc lập trong log các lượt này; không suy ra từ total inference.

## MySQL và trạng thái nghiệp vụ

`latest-session-readback.json`: READ ONLY trên aiva_iot:3306, user_id2, cửa sổ tạo UTC14:59:00–15:01:05 trả **events=[]**. Kết hợp trace không có execution, receipt committed hoặc confirmation hợp lệ: **chưa tạo lịch thật trong bốn lượt này**. Proposal 13:00–14:00 sau đó đã bị hủy trong workflow. Không tính ACK playback là confirmation hay mutation.

```sql
SELECT id,title,start_at,end_at,status,created_at,updated_at
FROM personal_events
WHERE user_id=2
  AND created_at >= '2026-12-11 14:59:00'
  AND created_at <= '2026-12-11 15:01:05'
ORDER BY id;
```

Không kết luận về dữ liệu được tạo sau cửa sổ này. Chưa có lượt kiểm thử conflict thực tế vì lượt Calendar rõ ràng chọn13:00–14:00 và Backend xác nhận không trùng. Chưa có Planning hoặc lịch lặp trong session review này.

Nguồn: latest-device-capture.json (UTF-8), AI_SERVER/logs/ai_server.log, UART private log được ghi trong uart-capture-state.json, latest-session-readback.json. Không chạy thêm Gemma/STT probe hoặc sửa hệ thống.
