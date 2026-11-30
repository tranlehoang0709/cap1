# PA-06 Planning Engine handoff

## Phạm vi và tiêu chí nghiệm thu

PA-06 tạo bản dự thảo read-only cho kế hoạch theo ngày, tuần, khoảng ngày, mục tiêu, deadline và giờ rảnh. Phiên PA-04 tiếp tục sở hữu voice handler và dialogue dùng chung.

| ID | Tiêu chí | Bằng chứng |
|---|---|---|
| PA06-A | Phân tích trong scope PA-06 sau khi được kích hoạt, giữ riêng tổng số buổi và số buổi mỗi tuần, kiểm tra bằng chứng và ràng buộc | A01–A05, 15 fixture |
| PA06-B | Dùng interval nửa mở có timezone, xử lý biên, occurrence và ngoại lệ đã được chuẩn hóa, gộp và trừ lịch bận | B01–B05, 6 fixture |
| PA06-C | Xếp slot đủ thời lượng, tôn trọng deadline, lịch bận, thời gian bắt buộc và thứ tự ưu tiên, báo phần thiếu | C01–C06, 9 fixture |
| PA06-D | Dùng giờ thức/ngủ có căn cứ và habit liên quan, áp dụng thời gian trực tiếp trước habit, chỉ gợi ý preference phù hợp | D01–D03, 3 fixture |
| PA06-E | Ràng buộc owner/session/revision, giữ slot không bị sửa, dùng một lần xác nhận toàn draft và chỉ đọc Backend | E01–E04, 6 fixture |
| PA06-F | Xác minh Gemma, Backend xác thực và voice khi có môi trường được phép | BLOCKED |

## Entrypoint

```python
semantic = PlanningSemantic(existing_intent_understanding)
reader = PlanningContextReader.for_session(session, backend_url, tool_service_token)
engine = PlanningEngine(session, reader, semantic)

analysis, schedule = await engine.analyze(
    transcript, activated=True, reference_time=now, request_context=audio_context,
)
draft = await engine.propose(analysis, schedule, request_context=audio_context)
reply = format_draft(draft)
```

- Mỗi engine gắn với một `AuthorizedSession`. Caller giữ instance trong vòng đời session đã xác thực. Khi route đã có kết quả phân tích cùng lượt, caller truyền `Analysis` và `Schedule` vào `propose` để tái sử dụng. Caller chỉ truyền `activated=True` sau tín hiệu planning rõ ràng.
- `Analysis.operations[0]` và `Entities` là contract semantic hiện có. `session_count` là tổng số buổi, `sessions_per_week` là tần suất. `Schedule` mang các thông tin riêng của việc xếp lịch mà contract dùng chung chưa biểu diễn. Kết quả Gemma phải có dẫn chứng trong transcript, còn owner, phiên và ID hoạt động do code cung cấp.
- `PlanningDraft` kết hợp `DialogueState`, `Schedule` và `Allocation`. `Allocation` có khoảng kế hoạch, slot, số hoạt động bắt buộc, phần thiếu, preference chưa đạt và đề xuất xung đột riêng. Mỗi slot mang nguồn free interval, thời lượng và trạng thái kiểm tra ràng buộc. `format_draft` tạo lời đọc tiếng Việt từ dữ liệu draft.
- `revise_activity(revision, activity, ...)` sửa một hoạt động đã chọn. `revise_from_text(revision, activity_key, transcript, ...)` phân tích một lượt sửa cho hoạt động đó. `propose(..., expected_revision=...)` dùng để thay toàn draft sau khi caller đã yêu cầu làm rõ và hợp nhất dữ liệu. Caller cấp clock hiện tại cho lượt sửa. `confirm(revision, text)` xác nhận proposal trong RAM và không cấp quyền tool. Trình tự hiển thị và xác nhận phải dùng chính revision người dùng đã thấy.

## Xếp lịch

- Tính các khoảng thức/ngủ theo ngày địa phương, kẹp theo khoảng yêu cầu, thời điểm hiện tại và deadline. Chuẩn hóa interval về UTC rồi gộp các khoảng bận giao nhau hoặc liền nhau. Trừ thêm khoảng cấm và giới hạn bằng các khung giờ bắt buộc trước khi sinh candidate.
- Xếp nhóm bắt buộc trước, rồi deadline sớm và thứ tự priority PA-11. Trong từng nhóm, chọn candidate theo thời gian người dùng ưu tiên, habit phù hợp, độ phân tán giữa các ngày và thời điểm bắt đầu. Trừ slot sau mỗi lượt. Nếu thiếu chỗ, thử xếp lại từ đầu với các hoạt động có cửa sổ hẹp hoặc thời lượng dài trước. Chỉ lấy phương án thứ hai nếu giữ được mọi hoạt động bắt buộc đã xếp và xếp thêm được ít nhất một hoạt động.
- Giới hạn tần suất theo tuần lịch bắt đầu thứ Hai. Khi chỉ có tần suất, số buổi yêu cầu được tính theo các tuần giao với khoảng kế hoạch đã xác định. Khi có cả hai, tổng số buổi là mục tiêu và tần suất là giới hạn mỗi tuần. Deadline chỉ có ngày được hiểu theo dạng “trước ngày đó”, nên biên là 00:00 ngày deadline. Thời lượng đề xuất mặc định là 30 phút và được ghi trên draft. Khung buổi dùng 06:00–12:00, 12:00–14:00, 14:00–18:00 và 18:00–23:00.
- Khi lịch bận kín, engine trả phần thiếu và các lựa chọn đổi kế hoạch. Nếu người dùng cho phép xem xét giờ trùng, các khoảng đó chỉ xuất hiện như đề xuất cảnh báo riêng. Draft thiếu slot không thể được xác nhận.

## Backend hiện có và điểm cần bổ sung

| Nguồn | Tái sử dụng | Dữ liệu còn thiếu |
|---|---|---|
| Calendar | `assistant.query` qua `BackendScheduleAdapter`, sử dụng delegation `schedule.query` | Occurrence trong khoảng, recurrence exceptions, trạng thái và dữ liệu xung đột. Truy vấn hiện trả bản ghi gốc và lọc theo thời gian của bản ghi đó. Reader phát hiện recurrence master và chặn xếp lịch. |
| Task | `assistant.query`, chế độ `incomplete`, lấy deadline, priority, status, progress | Thời lượng còn lại nếu có và khoảng giờ đã được ấn định. Deadline một mình không tạo busy interval. |
| Existing plan | `plan.query` tới `assistant-plan-progress` | Endpoint trả số buổi tổng hợp, thiếu start/end, trạng thái và liên kết từng buổi với task hoặc event. Reader chặn xếp lịch khi phát hiện plan đang hoạt động có buổi chưa thể kiểm chứng giờ. |
| Personal Memory | `AuthorizedSession.personal_memory()` chỉ đọc, Backend lọc owner, consent, expiry và deleted | Reader hiểu `profile.wake_time` và `profile.sleep_time` nếu contract trả về. Query hiện chỉ trả name, residence, preference và habit. Người dùng có thể cung cấp giờ còn thiếu cho draft. |

## Đề xuất tích hợp sau PA-04

Đề xuất thay đổi bên dưới chỉ dùng khi tích hợp sau.

| Thành phần | Thay đổi đề xuất |
|---|---|
| `understanding.py`, `schema.py`, `prompt.py` | Cho phép `IntentUnderstanding.analyze` nhận feature scope tùy chọn và chuyển scoped grammar, prompt cùng validator riêng của PA-06 vào đúng luồng planning. Entry point hiện dùng scoped `generation_schema`, `system_prompt`, `structured` và `guard` vì chữ ký `analyze` hiện chưa nhận scope. |
| `tool_contracts.py`, `tool_registry.py`, `tool_planning.py` | Giữ `PlanCreateArgs` như contract thực thi cũ. Kiểu này yêu cầu title, goal, start/end, duration và sessions_per_week. Draft chỉ có tổng số buổi hoặc có thời lượng khác nhau theo hoạt động cần contract thực thi mới được phê duyệt. Không ánh xạ tổng số buổi sang tần suất. Draft và confirmation trong RAM chưa tạo `ToolCall`. |
| Backend adapter và API | Thêm response đọc occurrence có start/end thực tế, status, exception và owner binding. Mở rộng plan progress với các buổi cụ thể và trả giờ thức/ngủ đã consent nếu có nguồn đã duyệt. Thay các kiểm tra coverage tạm thời bằng xác minh response mới. |
| `dialogue.py` | Giữ draft theo namespace session hiện có, chuyển follow-up khi pending còn hợp lệ. Chuyển đúng activity key hoặc hỏi lại khi mục tiêu sửa chưa rõ. Chuyển chính revision đã hiển thị vào confirmation. Giữ các phần chưa biểu diễn được ở trạng thái cần bổ sung. |
| `live_local.py` | Sau xác thực, chuyển vào PA-06 khi có tín hiệu lập kế hoạch rõ ràng hoặc pending PA-06 còn hợp lệ. Dùng clock của session, reuse Analysis nếu có và đọc bằng formatter/TTS hiện có. Giữ luồng General hiện tại cho transcript không được kích hoạt. |
| `voice_memory.py` | Khi chốt tích hợp, cân nhắc đưa bộ chọn semantic đã dùng vào một interface dùng chung. Bản dev này gọi helper batch hiện có, giữ các key do Backend cung cấp và không gọi parser PA-04 READ. |

Diff thiết kế cho điểm ghép. Các dòng dưới đây minh họa hướng thay đổi shared files và còn phụ thuộc vào hợp đồng Backend cũng như mã PA-04 tại thời điểm tích hợp.

```diff
--- understanding.py
+++ understanding.py
@@ IntentUnderstanding.analyze
- prompt = system_prompt(now, timezone)
+ prompt = system_prompt(now, timezone, features=features)
@@ structured request
- schema = generation_schema()
+ schema = generation_schema(features)
--- dialogue.py
+++ dialogue.py
@@ authenticated pending turn
+ # Tra cứu PlanningDraft theo owner/session và revision đã hiển thị.
+ # Chuyển sửa hoạt động vào revise_from_text, xác nhận vào confirm.
--- live_local.py
+++ live_local.py
@@ handle_local_voice_transcript, after authentication
+ # Gọi PA-06 khi có tín hiệu planning rõ ràng hoặc pending draft hợp lệ.
+ # Ưu tiên dùng lại Analysis cùng lượt. Trả format_draft qua response/TTS hiện có.
--- backend_schedule.py
+++ backend_schedule.py
@@ authorized schedule reads
+ # Truyền kết quả occurrence và từng buổi có mốc giờ sau khi Backend công bố API đọc.
--- tool_registry.py
+++ tool_registry.py
@@ PA-06 tools
+ # Chỉ nối các operation thực thi khi contract và cổng confirmation được duyệt.
```

Hợp đồng thực thi tương lai cần lấy snapshot đã xác nhận gồm owner, session, correlation, revision, payload bất biến và các bước có dependency rõ. Tái dùng `WorkflowOrchestrator` và `BackendReceipt` để giữ các bước thành công khi có lỗi từng phần. Các bước đã thành công được bỏ qua khi retry. Bước có kết quả chưa rõ phải có read-back hoặc đối soát trước khi quyết định retry. Khả năng lưu idempotency và các operation tạo plan, task, event cần được Backend xác nhận trước khi mở mutation.

## Bằng chứng chạy

```powershell
cd AI_SERVER
.venv-win/Scripts/python.exe -m pytest -v tests/test_planning_engine.py -p no:cacheprovider
.venv-win/Scripts/python.exe -m compileall -q app
.venv-win/Scripts/python.exe -c "from app.main import create_app; print(len(create_app().routes))"
```

39/39 fixture PA-06 đạt. Compile và khởi tạo ứng dụng đạt, 11 routes. Test parametrized thể hiện kết quả từng ca với lệnh trên. Test consent của Backend `requires post-commit readback` đạt và kiểm tra các predicate owner, consent, revocation, delete, expiry trên query fixture. Suite repository Calendar đạt.

Regression AI Server trên `test_pa_understanding.py`, `test_pa_dialogue.py`, `test_pa_tools.py`, `test_pa_workflow.py`, `test_pa_execution.py`, `test_calendar_voice.py` và `test_voice_memory.py` có 160 đạt và 21 lỗi. Lượt chạy chặn import cả bốn module PA-06 mới có cùng 21 lỗi và ghi nhận 0 lần thử import. Regression Backend trên `ownership.spec.ts` và `calendar.repository.spec.ts` có 35 đạt và 18 lỗi, tập trung ở các assertion auth HTTP của ownership nhận 401. Các lỗi này cần được xử lý trong phạm vi module tương ứng.

Draft sinh từ fixture có habit luyện đàn buổi tối, clock tham chiếu 30/11/2026 và đầu vào ba buổi mỗi buổi 30 phút tuần tới.

> luyện đàn · Bản dự thảo 1 · 3/3 buổi  
> 07/12 18:00–18:30 · luyện đàn (30 phút)  
> 08/12 18:00–18:30 · luyện đàn (30 phút)  
> 09/12 18:00–18:30 · luyện đàn (30 phút)  
> Một số buổi được xếp theo khung giờ thói quen phù hợp.  
> Bạn có đồng ý với toàn bộ bản dự thảo này không?

| Cổng | Kết quả |
|---|---|
| Planning Engine | PASS trên fixture độc lập |
| Semantic runtime | BLOCKED. Chưa gọi Gemma thật trong khi PA-04 kiểm thử. |
| Backend integration | BLOCKED. Chưa có lần chạy read-only với session được phép, và contract đọc thiếu coverage như trên. |
| Production voice integration | BLOCKED. Entrypoint chưa được gắn vào voice và chưa có bằng chứng Xiaozhi. |

Rủi ro còn lại gồm cách diễn đạt thời gian hoặc ràng buộc tiếng Việt chưa được parser hỗ trợ, semantics của deadline chỉ có ngày, và các phương án xếp lịch cần tìm kiếm sâu hơn hai lượt greedy. Cần bổ sung hợp đồng occurrence và buổi thuộc plan, sau đó xác minh read-only qua session hợp lệ và chạy regression của routing trước khi tích hợp voice.
