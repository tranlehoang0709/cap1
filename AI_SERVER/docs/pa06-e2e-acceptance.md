# Nghiệm thu PA-06 trên Gemma và MySQL cách ly

| Cổng | Kết quả |
|---|---|
| Gemma thật và contract tiếng Việt | PASS 8 ca inference. Hai ca xác nhận/từ chối đạt qua bộ phân loại deterministic của ứng dụng. |
| Planning Engine, revision và voice flow trong test | PASS 43/43 fixture. |
| Backend HTTP và dữ liệu MySQL test | PASS 2/2 ca runtime. Đọc owner, từ chối scope sai, lưu plan, liên kết task/event, lấy ID, chống lặp, xung đột và rollback đã có chứng cứ. |
| Recurrence, exception và consent trên DB runtime | BLOCKED. Schema 37 bảng được kiểm tra chưa có cột recurrence/exception và consent/habit mà code hiện dùng. |
| Xiaozhi end-to-end | BLOCKED. Chưa chạy hội thoại qua phiên thiết bị được xác thực với lịch lặp và Memory consent đầy đủ. |
| Regression toàn hệ thống | FAIL. Nhóm PA tập trung giữ nguyên 21 lỗi baseline. Các lượt suite rộng vẫn còn lỗi, xem dưới. |
| Tổng thể PA-06 | BLOCKED. |

## Gemma

llama.cpp báo bốn slot với context 131072, RTX 4060 Ti 16 GiB và model `ggml-org/gemma-4-e4b-it-GGUF:Q4_0`. Probe chạy tuần tự, kiểm tra tất cả slot rảnh trước inference. Giữ nguyên tiến trình và cấu hình. Inference ban đầu nhầm tổng số buổi với tần suất và bỏ mất ngày. Đã sửa prompt riêng PA-06 và chuẩn hóa theo bằng chứng trong câu. Log lưu raw output song song với contract sau kiểm tra. Phiên kiểm thử dùng clock 30/11/2026 để giữ expected date ổn định.

| Ca | Expected đã kiểm tra |
|---|---|
| 10 buổi tháng tới | Goal học tiếng Anh, tổng 10, tần suất rỗng, khoảng 01–31/12 |
| Gym 3 buổi mỗi tuần | Goal tập gym, tần suất 3, tổng và ngày kết thúc rỗng |
| 3 buổi luyện đàn trước thứ Năm | Tổng 3, mỗi buổi 30 phút, deadline 03/12 |
| Thêm thời lượng và giới hạn | 45 phút, giờ tối thiểu 18:00 |
| Bỏ thứ Bảy | Excluded weekday 5 |
| Tăng số buổi | Tổng 5, tần suất rỗng |
| Dời deadline | Deadline 10/12 |
| Chuyển một buổi | Loại ngày cũ của hoạt động đã chọn |
| Đồng ý lưu | `CONFIRM` từ bộ điều khiển deterministic |
| Thôi không lưu | `CANCEL` từ bộ điều khiển deterministic |

Raw output và contract từng ca nằm trong `artifacts/pa06-live-semantic-final.jsonl`. Log trước sửa và lượt trung gian nằm trong `artifacts/pa06-live-semantic.jsonl` và `artifacts/pa06-live-semantic-retest.jsonl`.

## MySQL và HTTP

Chạy MySQL 8.0 riêng ở loopback port 33406, datadir dưới `artifacts/pa06-mysql-isolated/data`. Bootstrap chỉ chạy các câu liên quan 37 bảng có trong DBML. SQL trong repo có thêm `auth_email_otps`, được loại khỏi danh sách nạp test. Không sửa file schema hay chạy DDL lên DB ứng dụng. Hai owner và hai thiết bị đều là dữ liệu tổng hợp của instance test.

Nest chạy các controller và repository thật trên HTTP loopback, dùng JWT test ký bởi `JwtService` với owner, session và thiết bị. Chưa xác minh khâu cấp session qua thiết bị thật. Owner B có sự kiện trùng giờ target, nhưng Owner A đọc lịch rỗng và lưu được plan. Token B gắn thiết bị A và token chỉ đọc gửi lệnh ghi đều bị từ chối. Trước khi xác nhận có 0 plan. Sau commit, plan ID 1 liên kết với 1 event, 1 task và 1 receipt. Replay vẫn giữ nguyên các số đếm. Hai yêu cầu dùng snapshot cũ hoặc có overlap đều trả 409. Rollback được kiểm tra bằng tài khoản MySQL test bị từ chối INSERT vào `personal_tasks` sau khi transaction đã đi qua các INSERT plan/event. Plan/event/task giữ `[1,1,1]` và receipt giữ nguyên.

Metadata MySQL xác nhận các cột `recurrence_rule`, `series_id`, `recurrence_exception`, `consented_at`, `consent_revoked_at` và `habit_time` không xuất hiện trên schema test. Source có DDL lịch với cả JSON và VARCHAR ở hai lịch sử migration khác nhau. Chưa có dữ liệu recurrence thật để xác nhận encoding và chưa có căn cứ để sử dụng Memory trong schema này. Đường đọc một lần, liên kết buổi thuộc plan và mốc UTC đã qua MySQL. DAILY/WEEKLY và exception chỉ có bằng chứng fixture.

## Regression và thay đổi

- Backend toàn suite chạy trên cổng MySQL cách ly đạt 612, lỗi 16, skip 17. Ba suite còn lỗi là REST Personal Assistant cũ, Live Chat và Application Wiring. Lần chạy ban đầu dùng mặc định của fixture REST và tạo database kiểm thử tên ngẫu nhiên. Lượt dùng để báo cáo đã ghim các biến kết nối sang instance cách ly.
- 18 lỗi ownership trước đó là fixture đọc tên cấu hình cũ. Thêm khóa typed giống guard runtime, giữ nguyên assertion và production guard. Module test AI HTTP được cấp dependency Personal Assistant mà controller hiện cần, đồng thời để lỗi DI xuất hiện qua runner thay vì kết thúc Jest. Nhóm ownership, PA-06 logic và Backend PA-06 đạt 72/72.
- Sửa readback Personal Assistant trong phạm vi PA-06 để bỏ step đã xóa, hỗ trợ hai tên cột thứ tự session và giữ tổng khai báo của plan legacy khi chưa materialize đủ. Điều này giải quyết ba ca riêng của PA-06 mà không đổi schema.
- AI Server lượt suite rộng đạt 1131, lỗi 69, lỗi setup/runtime 10 và deselect 1. Lượt đầy đủ chờ vô hạn ở `test_silent_peer_times_out_and_releases_capacity`, nên tách ca đó để lấy tổng kết phần còn lại. Nhóm tập trung gồm fixture mới đạt 203, lỗi 21 như baseline. Python compile và TypeScript kiểm tra kiểu đạt.

File source sửa phiên này gồm `app/personal_assistant/planning_semantic.py` và `BE/src/modules/personal-assistant/personal-assistant.repository.ts`. File test và runner gồm `AI_SERVER/tests/pa06_live_semantic_probe.py`, `BE/test/pa06.mysql.integration.ts`, `BE/jest.pa06-mysql.config.cjs`, `BE/test/ownership.spec.ts` và `BE/test/ai-http.spec.ts`.

Điều kiện còn thiếu là schema 37 bảng được dùng thực tế có capability recurrence và consent, một owner/thiết bị test được cấp quyền trên môi trường cách ly, cùng việc xử lý regression đang lỗi. Khi có các điều kiện đó, phải chạy lại toàn hội thoại trên entrypoint Xiaozhi và đối chiếu với plan, task, event và receipt trong MySQL.

## Đối chiếu schema đang triển khai và kiểm thử lại

Nguồn thiết kế trong repo là `BE/src/database/AIVA_IoT_V1_5_DATABASE_BASELINE.dbml`. Lịch sử Git của DBML/SQL trên HEAD gồm `30476827`, `9c71c77e`, `63b00813`. MySQL cấu hình trong Backend trả đúng 37 bảng qua `INFORMATION_SCHEMA`. DBML cũng có 37, còn SQL bootstrap có 38 vì thêm `auth_email_otps`. Hai bản 37 bảng khác nhau ở các cột nghiệp vụ. Bản cách ly mới được tạo lại từ 37 câu `SHOW CREATE TABLE`, giữ khóa và default, dùng dữ liệu tổng hợp. Kết nối tới instance đang triển khai chỉ chạy truy vấn đọc metadata và thống kê encoding tổng hợp.

| Bảng, trường | DBML / bản test bootstrap trước | MySQL đang triển khai / bản sao test mới | Quyết định PA-06 |
|---|---|---|---|
| `personal_events.id`, `user_id`, `plan_id` | `id BIGINT PK`, `user_id BIGINT NOT NULL FK users.id`, `plan_id BIGINT NULL FK personal_plans.id` | `id BIGINT NOT NULL PK AUTO_INCREMENT`, `user_id BIGINT NOT NULL FK users.id`, thiếu `plan_id` | Ghi cột liên kết khi có. Schema đang triển khai dùng danh sách event có thứ tự trong receipt hiện có. Readback đối chiếu owner của plan, task và event. |
| `personal_events.start_at`, `end_at`, `timezone` | `DATETIME NOT NULL`, `DATETIME NULL`, thiếu timezone | `DATETIME NOT NULL`, `DATETIME NULL`, `VARCHAR(64) NOT NULL` không có default | Ghi timezone khi cột có mặt. So sánh occurrence theo timestamp, dùng biên nửa mở. |
| `personal_events.recurrence_rule`, `recurrence_exceptions` | Thiếu cả hai. Group I từng đề xuất `recurrence_rule JSON NULL`, `series_id VARCHAR(36) NULL`, `recurrence_index INT NULL`, `recurrence_exception TINYINT NOT NULL DEFAULT 0` | `VARCHAR(500) NULL DEFAULT NULL`, `JSON NULL DEFAULT NULL`, thiếu các cột Group I. Interval và điều kiện dừng nằm trong rule khi dùng RRULE. | DAILY/WEEKLY, INTERVAL, COUNT và UNTIL chạy trên bản sao thật. Truy vấn production trả 0 dòng recurrence và 0 dòng exception. Không có bằng chứng để gán nghĩa cho JSON exception khác rỗng. Cả context và commit chặn trường hợp đó. |
| `personal_events.status` | `VARCHAR(24) NOT NULL DEFAULT scheduled` | `VARCHAR(20) NOT NULL DEFAULT scheduled` | Hủy/xóa event không chiếm giờ. Trạng thái hủy/dời cho một occurrence trong JSON còn cần contract chính thức. |
| `personal_tasks.plan_id`, `event_id`, thứ tự, `due_at` | `plan_id BIGINT NULL FK personal_plans.id`, `event_id BIGINT NULL FK personal_events.id`, `session_number INT NULL`, `due_at DATETIME NULL` | `plan_id BIGINT NULL FK personal_plans.id`, thiếu `event_id`, `step_order INT NULL`, `due_at DATETIME NULL` | Map buổi qua thứ tự task và receipt. Không suy diễn giờ bắt đầu từ `due_at`. Liên kết lịch của plan lịch sử cần dữ liệu có quan hệ rõ. |
| `personal_plans` | `start_date DATE NULL`, `end_date DATE NULL`, `total_sessions INT NOT NULL DEFAULT 1`, status mặc định `active` | `start_at DATETIME NULL`, `target_end_at DATETIME NULL`, `confirmed_at DATETIME NULL`, status mặc định `draft`. Cả hai dùng `id BIGINT PK` và `user_id BIGINT NOT NULL FK users.id`. | Ghi mốc giờ đầy đủ và trạng thái đã xác nhận trên schema đang triển khai. Giữ dạng ngày và tổng buổi trên schema cũ. |
| `personal_memories` | `memory_key VARCHAR(120) NOT NULL`, `memory_value TEXT NOT NULL`, không có consent hoặc habit time | `memory_type VARCHAR(50) NOT NULL`, `content TEXT NOT NULL`, `consented_at DATETIME NOT NULL`. `consent_revoked_at`, `expires_at`, `deleted_at` là DATETIME nullable. `habit_time TIME NULL`, `habit_period VARCHAR(20) NULL`, `habit_frequency VARCHAR(20) NULL`, `habit_recurrence JSON NULL`. Cả hai có `id BIGINT PK`, `user_id BIGINT NOT NULL FK users.id`. | Dùng reader PA-04 hiện có. MySQL trả đúng habit đã consent của owner A, loại bản ghi bị thu hồi và của owner B. Không sửa PA-04. |

Metadata đầy đủ về kiểu, nullable, default và PK/FK nằm trong `artifacts/pa06-deployed-schema-readonly.json`. DDL đã dùng cho bản sao nằm trong `artifacts/pa06-deployed-ddl-only.json`. Không cần DDL mới cho liên kết buổi, recurrence cơ bản hay consent. Cần đặc tả hoặc mẫu dữ liệu đã loại thông tin cá nhân để xác định encoding hủy/dời bên trong `recurrence_exceptions`.

### Bằng chứng chạy đợt này

- HTTP và MySQL trên schema đang triển khai đã sao chép · **4/4 PASS**. Bao gồm quyền đọc/ghi, link buổi qua receipt, rollback, idempotency, owner isolation, consent, DAILY/WEEKLY, interval và timezone. Xung đột occurrence trả 409 khi commit. JSON exception không nhận diện được bị chặn ở cả đọc và ghi. Ca hủy/dời bằng JSON chính thức vẫn BLOCKED. Xem `artifacts/pa06-deployed-layout-mysql.txt`.
- AI Server · 204 PASS, 21 FAIL ở nhóm kiểm tra tập trung cùng 21 tên lỗi baseline. Nhóm này có 44 fixture PA-06, thêm cách nói «Không học thứ Bảy». Đã thêm đường bổ sung giờ thức/ngủ vào draft đang chờ.
- Regression rộng đối chiếu với lượt trước phần chỉnh schema, cùng suite và cùng cổng MySQL cách ly cho Backend. Backend giữ 612 PASS, 16 FAIL, 17 SKIP và cùng ba suite lỗi. AI Server giữ 69 FAIL và 10 ERROR với cùng 79 test ID, tăng từ 1131 lên 1132 PASS do thêm một biến thể câu nói, và tách cùng một ca treo. Đây là đối chứng với baseline đã có PA-06 trước đợt tương thích schema, chưa phải đối chứng với một snapshot đầy đủ từ trước khi dự án bắt đầu PA-06. Bằng chứng nằm trong `artifacts/pa06-schema-be-regression.txt` và `artifacts/pa06-schema-ai-regression.txt`.
- Ca WebSocket bị treo chạy riêng với deadline 8 giây, stack dừng ở `WebSocketTestSession.receive` tại `test_lan_bootstrap.py:313`. Không can thiệp module WebSocket dùng chung. Xem `artifacts/pa06-ws-bounded.txt`.
- Nghiệm thu Xiaozhi thực tế vẫn BLOCKED. Trong nguồn client và cấu hình đã kiểm tra không tìm được phiên test đã cấp quyền cho bản sao schema. Kiểm thử HTTP dùng JWT test của Nest để xác minh scope, session và owner của endpoint. Nó chưa đi qua phiên cấp quyền thiết bị hoặc vận chuyển Xiaozhi.

Các file sửa đợt này gồm `BE/src/modules/calendar/calendar.repository.ts`, `planning-commit.ts`, `planning-occurrences.ts`, `BE/test/pa06.mysql.integration.ts`, `AI_SERVER/app/personal_assistant/planning_semantic.py`, `AI_SERVER/app/services/planning_voice.py` và `AI_SERVER/tests/test_planning_engine.py`.

## Ngoại lệ lịch lặp, vòng đời liên kết và WebSocket

Đã rà `recurrence_exceptions` trong Backend, AI Server, frontend, test và lịch sử Git giới hạn theo các thư mục source. Cột JSON xuất hiện trong metadata MySQL đang triển khai. Source chỉ đọc cột đó để phát hiện trường hợp cần chặn. Không tìm thấy DTO, endpoint, service hay client ghi JSON này để hủy/dời một occurrence. Migration Group I mô tả một cách lưu khác bằng dòng riêng có `series_id`, `recurrence_index` và `recurrence_exception`. Kiểu dòng riêng đã có fixture, nhưng schema 37 bảng đang triển khai thiếu ba cột đó. Ca MySQL của schema đang triển khai tiếp tục chứng minh JSON chưa biết bị chặn khi đọc và khi lưu. Nghiệm thu hủy/dời thực tế vẫn BLOCKED do thiếu contract của writer.

### Đề xuất JSON chờ duyệt

```json
{
  "version": 1,
  "items": [
    {
      "original_start_at": "2026-12-03T11:00:00Z",
      "action": "cancel"
    },
    {
      "original_start_at": "2026-12-05T11:00:00Z",
      "action": "move",
      "starts_at": "2027-01-10T12:00:00Z",
      "ends_at": "2027-01-10T13:00:00Z"
    }
  ]
}
```

Timestamp gốc định danh occurrence đã tính từ series và timezone trước khi áp dụng ngoại lệ. Mỗi timestamp gốc xuất hiện tối đa một lần và phải hợp lệ theo RRULE, kể cả `COUNT` và `UNTIL`. `cancel` bỏ occurrence gốc. `move` bỏ occurrence gốc và dùng khoảng mới theo biên nửa mở, kể cả khi ngày mới nằm sau giới hạn của series. Đọc khoảng ngày phải tìm cả ngoại lệ có giờ mới giao với khoảng đó. Version, action, timestamp hoặc identity chưa nhận diện làm cả draft và commit trả blocker. Đề xuất chỉ sử dụng cột JSON hiện có và chưa được áp dụng vào production hay dùng để tuyên bố PASS hủy/dời.

### Liên kết plan, task và event

Receipt `pa06.plan.commit` trong `audit_logs` không có TTL trong schema. Không tìm thấy job xóa receipt trong source production đã rà. Các lệnh xóa audit tìm được thuộc cleanup của MySQL test. Vì chưa có cam kết lưu audit lâu dài, các plan mới trên layout thiếu `event_id` ghi liên kết theo task trong khóa `personal_tasks.result.pa06_event_id`. Layout có FK vẫn dùng FK. Receipt giữ vai trò replay theo operation ID và đọc tương thích các plan lưu bằng phiên bản trước.

Readback kiểm tra plan và event cùng owner, lấy giờ từ event hiện tại và không suy diễn từ deadline task. Đổi giờ event cập nhật ngay kết quả đọc. Event bị xóa không còn là occurrence bận. Task bị xóa/hủy mất liên kết buổi, còn event đang hoạt động vẫn là lịch độc lập. Receipt cũ mất hoặc hỏng khiến link legacy thiếu được trả rỗng. Với link mới, MySQL test xóa receipt, sửa giờ, đọc lại từ pool/repository mới, đối chiếu owner khác và kiểm tra xóa event/task. Việc tái tạo pool/repository xác minh liên kết lưu trong DB, chưa phải restart server production. Replay bằng receipt vẫn cần receipt còn tồn tại.

### WebSocket

Trace cũ dừng ở phía client tại `receive()`, sau khi hello đã hoàn tất. Orchestrator dùng `LISTENING` cả ở trạng thái đợi lượt đầu tiên. Server đặt lại bộ đếm idle trong mọi vòng timeout ở trạng thái đó, kể cả khi client chưa gửi `listen.start`. Điều kiện miễn timeout hiện yêu cầu một turn thật còn nhận input. Thời lượng idle không đổi. Timeout gửi close 1008 và giải phóng slot qua cleanup. Việc ghi log không được ngăn close khi runtime không cung cấp turn reference. Suite Planning Engine + LAN WebSocket đạt 69/69, gồm ca client im lặng đóng và mở lại liên tục ba lần. Đây là test giao thức LAN cô lập của repo, chưa phải bằng chứng hội thoại Xiaozhi thật.

### Thiết bị kiểm thử và regression

- Test MySQL 37 bảng đạt **6/6**. Đăng ký, tạo yêu cầu ghép cặp, duyệt và cấp credential đi qua service thật. HTTP `/internal/devices/authorize` qua guard thật trả đúng owner và thiết bị. Endpoint Memory dùng cùng credential trả habit đã consent và từ chối owner B. Endpoint cấp delegation trả scope `planning.commit` gắn đúng thiết bị, owner và session. Credential sai bị từ chối. Credential test không xuất hiện trong bằng chứng. Xem `artifacts/pa06-receipt-auth-mysql.txt`.
- Backend toàn suite giữ **612 PASS, 16 FAIL, 17 SKIP** và cùng ba suite lỗi baseline. AI Server toàn suite chạy cả ca trước đây bị treo, đạt **1137 PASS, 65 FAIL, 10 ERROR**. Đối chiếu test ID không có lỗi mới. Bốn lỗi gateway/LAN trước đây đã qua, và ca WebSocket im lặng chuyển từ treo sang PASS. Xem `artifacts/pa06-final-be-regression.txt`, `artifacts/pa06-final-ai-regression.txt` và `artifacts/pa06-final-ws-focused.txt`.
- File sửa gồm `AI_SERVER/app/api/lan_robot.py`, `BE/src/modules/calendar/calendar.repository.ts`, `BE/src/modules/calendar/planning-commit.ts`, `BE/test/pa06.mysql.integration.ts` và báo cáo này. Không có DDL mới, production mutation hay restart dịch vụ đang chạy.

Kết luận **BLOCKED** cho hội thoại end-to-end Xiaozhi, cả client giao thức thực tế và thiết bị vật lý. Đã chứng minh khâu cấp quyền bằng credential test và có bằng chứng Gemma thật trước đó. Chưa kết nối các khâu đó thành một phiên voice thực tế lưu dữ liệu MySQL, và chưa có bàn giao contract JSON đã duyệt để tạo dữ liệu hủy/dời cho kịch bản bắt buộc. Cần xác nhận contract đề xuất hoặc cung cấp đặc tả chính thức tương đương.
