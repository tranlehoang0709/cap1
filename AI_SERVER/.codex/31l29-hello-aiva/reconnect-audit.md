# Reconnect audit after V9 flash — 11 December 2026

Read-only investigation. No firmware reset, flash, source change or business test was performed in this investigation. Times below are UTC+7.

## Findings

Logs prove WebSocket disconnections and automatic reconnections. They do not prove ESP32 reboot. Historical UART capture ended shortly after the 16:44 flash boot; there is no UART reset-reason/panic/heap/stack/power telemetry for 17:12–17:14.

Three playback turns timed out because the Server did not receive matching complete ACK within about 2.06 seconds after sending the final audio frame. Each received ready ACK, but neither complete nor failed ACK was captured before its deadline. This differs from the previously fixed explicit failed-ACK handling.

| Disconnect | Old session | Reconnected | New session | Evidence immediately preceding disconnect |
|---|---|---|---|---|
|16:46:14.829|6296c59d383dad93|16:46:18.597|bdd112b3c70f857d|close 1000; no adjacent pipeline error identifying a cause|
|17:12:42.619|bdd112b3c70f857d|17:12:49.611|961e257f1127dc82|playback timeout at 17:12:36.471, close 1000 6.147 s later|
|17:13:58.358|961e257f1127dc82|17:14:07.970|3b4ef22323418c67|playback timeout at 17:13:57.862, close 1000 0.496 s later|

Close code 1000 and an empty reason do not identify a power reset or the originating endpoint. No Server close 1008/1011 or HTTP 409 is evidenced at these moments. Gateway does not persist enough close-direction detail to attribute the origin conclusively.

## Last five voice turns

|Time / turn|STT verbatim|Path / result|Pre-TTS reply verbatim|Playback|
|---|---|---|---|---|
|17:11:53 / 6303e6507ff9d770|tạo lịch học chiến đức vào ngày 10 tháng 1 năm 2027 từ 7 giờ tối đến 8 giờ tối.|Direct Calendar CREATE proposal; draft WAITING_CONFIRMATION|Lịch học chiến đức, ngày 10 tháng 1 năm 2027, từ 19 giờ đến 20 giờ. Bạn xác nhận lưu chứ?|111 frames, no complete ACK; 2058 ms wait timeout; whole turn 24426 ms|
|17:12:28 / 60c061b88be1e60e|tạo lịch học tiếng đất vào ngày 10 tháng 1 năm 2027 từ 7 giờ tối đến 8 giờ tối.|Required event_create_proposal, title=học tiếng đất, period_text=ngày 10 tháng 1 năm 2027; existing pending blocks new CREATE|Bạn hãy xác nhận hoặc hủy yêu cầu đang chờ trước.|41 frames, no complete ACK; 2067 ms timeout; whole turn 20975 ms|
|17:13:06 / 5bef5a347b769827|Hello Aiva Tạo lực học chiến đất vào ngày 10 tháng 1 năm 2027 từ 7 giờ tối đến 8 giờ tối.|Required event_create_proposal, title/query=Lực học chiến đất, period_text=10 tháng 1 năm 2027; new proposal|Lịch lực học chiến đất, ngày 10 tháng 1 năm 2027, từ 19 giờ đến 20 giờ. Bạn xác nhận lưu chứ?|113 frames, complete accepted 1361 ms after final frame|
|17:13:31 / 990a4872c4cc3e2b|Tạo lịch học tiếng Đức vào ngày 10 tháng 1 năm 2027 bắt đầu lúc 7 giờ tối đến 8 giờ tối.|Required pending_response kind=confirm, evidence=entire current transcript. Guard converts to clarify; no confirmation authority inferred from a repeated CREATE request.|Bản nháp vẫn được giữ. Bạn muốn xác nhận, sửa thông tin hay hủy đề xuất?|59 frames, complete accepted 1310 ms after final frame; whole turn 7982 ms|
|17:13:45 / e0b23e1cde0dea6a|Hỏi ý đề chốc|Required pending_response kind=explain; valid pending is read|Giữ bản nháp lực học chiến đất, ngày 10 tháng 1 năm 2027, từ 19 giờ đến 20 giờ. Chưa lưu lịch. Bạn muốn xác nhận, sửa hay hủy đề xuất?|141 frames, no complete ACK; 2067 ms timeout; whole turn 17507 ms|

These are literal STT strings, not a claim that the user spoke those words. In particular “Hỏi ý đề chốc” cannot be classified as a correct recognition without ground truth. No mutation success or CREATE receipt is evidenced in these five turns; proposals are not saved events.

Pending survived the first timeout within session bdd112b3c70f857d. Session 961e257f1127dc82 demonstrably held a pending proposal across its next two turns. There is no post-reconnect user turn in 3b4ef22323418c67 at the audit snapshot, so draft/history recovery in that newest session is unverified. Confirmation proof must not be transferred across sessions.

## Source and cause boundaries

- AI_SERVER/app/services/robot_transport.py:20, 340–369: 2.0 s ACK grace, limited to one paced frame of estimated tail. Proven first error is absent playback completion evidence before this deadline. Why the device did not send/complete the ACK is not established.
- AI_SERVER/app/services/playback.py:167: AudioError timeout becomes TTSError TIMEOUT; orchestrator records ERROR. This is playback completion failure, not a proven Gemma inference failure.
- AI_SERVER/app/api/lan_robot.py:152–169 and 223–238: failed-turn recovery retains the socket and sends cancelled; idle receive polling does not impose the old 45 s disconnect. The first timeout at 17:12:05 was followed by another turn in the same session, demonstrating that this timeout does not invariably close the socket.
- xiaozhi-esp32/main/application.cc:1166–1167: the existing BOOT chat toggle closes the audio channel if already Listening. WakeWordInvoke has a similar close branch at 1869–1873. A second activation while Listening can therefore look like a reconnect. No contemporaneous button/wake UART exists to prove that this caused these particular disconnections.
- xiaozhi-esp32/main/protocols/websocket_protocol.cc:101–104: CloseAudioChannel drops the socket; it does not call esp_restart.
- AI_SERVER/app/robot_gateway.py:166–211: proxy terminates the paired transport when a side ends; code alone does not establish which endpoint closed first in the historical sessions.

Do not attribute the issue to Hello AIVA, BOOT, heartbeat, watchdog, RAM, power or firmware reboot without additional evidence. The minimum next diagnostic, if authorized, is continuous UART observation without reset during normal user interaction, correlating complete/failed ACK, audio drain, wake/button events, uptime and any reset reason with Server timestamps. Do not simply increase the ACK grace or change firmware before establishing the missing-ACK cause.
