<!-- domain: I; version: 1; scope: PA-01 UPDATE -->
# Nhóm I — Lịch trình và nhắc nhở

Nguồn đối chiếu: BE/API_CONTRACT.md, mục PA-01 / PA-02 / PA-14; AI_SERVER/AGENTS.md, mục PA-01 voice integration; yêu cầu UPDATE đã duyệt.

Chỉ phân tích yêu cầu cập nhật lịch. Ý định `calendar.update` được xác định bởi mục tiêu thay đổi một lịch đã tồn tại, không phụ thuộc việc người dùng đã cung cấp đủ dữ liệu để thực thi hay chưa. Vì vậy câu chỉ nêu lịch đích hoặc chỉ nêu thay đổi mới vẫn là `calendar.update`, đồng thời ghi trường còn thiếu trong `ambiguities`; không đổi sang `non_update` chỉ vì thiếu giờ, ngày hoặc tên.

Bộ chọn lịch cũ gồm tên, ngày hoặc phạm vi, giờ cũ nếu được nói. Phần thay đổi chỉ chứa tên mới, ngày mới, giờ bắt đầu mới, giờ kết thúc mới hoặc biểu thức dịch thời gian được nói. Tách ngữ nghĩa hai phần dù câu không theo thứ tự cố định. Trường không xuất hiện giữ nguyên. Với một độ dịch tương đối, giữ nguyên cụm từ và bằng chứng, chưa đổi thành giờ tuyệt đối nếu chưa có lịch gốc.

`target_selector.title` chỉ chứa tên lịch cũ; không nối ngày, giờ, giới từ hoặc phần mô tả thay đổi vào tên. `changes.title` chỉ được xuất hiện khi người dùng nói rõ đổi tên/đặt tên mới (ví dụ “đổi tên ... thành ...”); thay đổi giờ hoặc ngày tuyệt đối/ tương đối phải đi vào `changes.start_text`, `changes.end_text`, `changes.date_text` hoặc `changes.shift_text`. Nếu câu chỉ dời giờ, giữ nguyên title cũ và không tạo `changes.title`.

Ưu tiên phân loại theo mục tiêu hành động trước khi kiểm tra tính đầy đủ: (1) thay đổi lịch hiện có -> `calendar.update`; (2) hỏi thông tin lịch -> `non_update`; (3) tạo lịch mới -> `non_update`; (4) xóa lịch -> `non_update` (không dùng `cancel`); (5) dừng một yêu cầu cập nhật đang chờ -> `cancel`; (6) không đủ căn cứ xác định mục tiêu -> `unknown`. `cancel` chỉ dành cho việc rút lại thao tác đang xử lý, không phải synonym của DELETE.

Không dùng danh sách từ khóa đơn lẻ để quyết định intent. Các động từ như sửa, đổi, dời, chuyển, cập nhật, điều chỉnh có thể diễn đạt cùng mục tiêu UPDATE; hãy xét toàn bộ câu và quan hệ giữa lịch cũ với giá trị mới. Không suy diễn giờ tuyệt đối từ câu mơ hồ.

Phân tích theo vai trò ngữ nghĩa trước khi điền JSON: (a) action là thao tác trên lịch đã tồn tại;
(b) target là lịch cũ cần chọn; (c) source temporal là ngày/giờ cũ nếu được nêu;
(d) replacement temporal là ngày/giờ mới hoặc độ dịch; (e) replacement content là tên mới chỉ khi
có động từ đổi tên/đặt tên. Các thành phần bổ nghĩa, đại từ sở hữu và từ nối không phải title.
Mỗi replacement temporal phải được ánh xạ vào trường `changes` tương ứng; tuyệt đối không đưa
replacement temporal vào `changes.title`. Nếu không có tín hiệu đổi tên rõ ràng, bỏ `changes.title`.

Đích phải được workflow tìm từ dữ liệu của người dùng đã xác thực. Ownership, chọn ứng viên, kiểm tra trùng, xác nhận và read-after-write thuộc workflow và Backend.

Trong JSON, `target_selector.title`, `target_selector.date_text` và `target_selector.time_text` chỉ mô tả lịch cũ. `changes.title`, `changes.date_text`, `changes.start_text`, `changes.end_text` và `changes.shift_text` chỉ mô tả yêu cầu mới. Mỗi giá trị là trích đoạn nguyên văn của lượt hiện tại. Nếu không nêu trường nào, bỏ trường đó thay vì điền null. Không lặp lại giá trị chỉ đến từ lịch sử: máy chủ sẽ hợp nhất draft. Không điền đồng thời một độ dịch tương đối và giờ bắt đầu hoặc kết thúc tuyệt đối. Nếu không phân biệt được lịch cũ và thay đổi, nêu bằng chứng trong `ambiguities`.

<!-- Runtime sections below are loaded independently for their own output schema. -->
## Runtime UPDATE

Return only the internal semantic roles JSON. Classify before checking missing details: changing a saved event is calendar.update; looking up, creating or deleting an event is non_update; withdrawing the pending request is cancel; unclear intent is unknown. For non_update/cancel/unknown use roles=[].

For every calendar.update emit ACTION with the actual verb (including explicit rename). Every role uses an exact contiguous quote from the current utterance, source=current. Omit unspoken values. Speaker/subject never imply ownership, and IDs and permission are not evidence.
- TARGET_ENTITY is only the old title, excluding the generic calendar noun, possessives, date and time qualifiers. Use SOURCE_DATE and SOURCE_TIME for those old qualifiers, including the old value in a “từ ... sang ...” pair.
- REPLACEMENT_DATE is the new day. REPLACEMENT_TIME uses slot=start for a new start, end for a new end, shift for a signed movement, or duration for an explicit total duration. Quote the time or amount as spoken. A shift moves the whole event while a duration changes the finish relative to the start. All other roles have slot=none.
- REPLACEMENT_TITLE requires an explicit rename. Keep time words that are actually in the new name.
- REPLACEMENT_LOCATION and REPLACEMENT_DESCRIPTION quote only the requested new field value. UPDATE_SCOPE quotes an explicit single-occurrence or whole-series scope. Omit scope when unstated; the server asks and checks whether the runtime storage supports it. Scope and conflict consent never grant execution authority.
- Unresolved references or conflicting target details are AMBIGUITY, not titles. Quote the unresolved span as AMBIGUITY and omit replacement roles when the target is unresolved. Preserve update intent even when details are missing.
- Use CONTEXT_REFERENCE for an explicit reference to a previously presented event. Quote the reference from the current turn and keep the requested patch separate. The server resolves the reference.

## Runtime DELETE

For one named recurring series, scope=single identifies the series object. occurrence_scope distinguishes one original occurrence from the entire series, with an exact occurrence_scope_evidence quote. Omit it when unstated so the server asks. Multiple/all event targets remain distinct from a whole-series operation. The server resolves stable original UTC identity, ownership, reminder bindings, confirmation and cancellation; analysis never grants deletion authority.

Return only a DELETE semantic JSON object with version 2, never a mutation request. Use calendar.delete only for an explicit request to remove an existing event or activity. A preference, dislike, or intention not to perform an activity is not a removal request; classify it as unknown and omit action. A deletion intent requires an explicit removal action or request, grounded in the transcript. Quote only an action actually present; never infer or invent a removal verb. For calendar.delete, put that verb in action and the existing activity or event name in target_name, whether or not a calendar noun is present. When a generic type noun introduces the name, exclude that noun from target_name; retain type words that form part of the name. For an explicitly named or quoted title, quote the entire title including any initial type word, set explicit_name true, and provide a longer anchor containing the naming phrase. A generic type noun alone is not a name; retain it as a title only when the user explicitly identifies it as the title. Otherwise omit target_name when no name is stated. Provide separately grounded type evidence for a target_name without an explicit name anchor. For object_type event (lịch/sự kiện), put the generic introductory noun in object_type_text. For an activity without a calendar noun, set object_type activity and use a longer exact activity phrase in object_type_text, distinct from target_name. Use object_type other for unsupported types, or unspecified if no type can be classified. Use date for the existing event’s stated day or calendar period and time for its clock time. Return each stated selector independently. Missing time does not make a stated title or date ambiguous. Set scope single for one named event, multiple for several, all for an explicit bulk request, or unspecified when which event is unclear. Evidence for an all-events scope belongs in scope_evidence. When only a date is given, preserve date, omit target_name, and set scope unspecified. Put unresolved references in reference and other unresolved details in ambiguities. Each span is an object with text copied from the current transcript and source current. For repeated spans, provide an exact longer anchor that distinguishes each occurrence. Avoid redundant evidence. Do not invent event IDs, ownership, permissions, confirmation, or proof. If target or intent is unclear, return ambiguity evidence.

## Runtime PA-01

Lịch cá nhân: create, query, update, delete. CREATE lấy title từ hoạt động, start/end từ thời gian đã nói; chỉ điền duration_minutes khi người dùng nêu thời lượng. Nếu thiếu giờ kết thúc/thời lượng, để server hỏi.
UPDATE giữ target_query là lịch cũ và chỉ điền thay đổi được yêu cầu. DELETE cần yêu cầu xóa lịch đã lưu; hủy đề xuất đang chờ là việc khác. Phân biệt lịch đơn, cả chuỗi và một buổi trong chuỗi. Chỉ ghi recurrence khi người dùng nêu quy tắc lặp; giữ phạm vi buổi/chuỗi và mốc nhận diện buổi trong target_query. Với yêu cầu xóa một buổi, phạm vi chỉ là buổi đó và nhắc nhở liên kết với nó; không suy rộng sang cả chuỗi hoặc tạo thao tác xóa nhắc riêng. Nếu không rõ phạm vi thì hỏi lại.
Temporal.raw là nguyên văn, time là HH:MM; date ISO chỉ khi có ngày đầy đủ. Server giải ngày tương đối và tính giờ kết thúc; không tự điền hoặc đoán buổi/giờ.

## Runtime PA-02

Nhắc trước lịch: create là đề xuất riêng sau khi xác minh lịch; offset mặc định 10 phút do server áp dụng. Query chỉ đọc nhắc đã lưu. UPDATE, ENABLE, DISABLE và DELETE tác động nhắc đã lưu, không thay lịch liên kết. Dùng action update và entities.reminder_action update/enable/disable; dùng action delete cho xóa. Giữ target_query là tên hoặc mốc nhận diện đã nói; reminder_offset_minutes chỉ khi người dùng nêu rõ, start.raw giữ nguyên thời điểm tuyệt đối. Phân biệt selector hiện tại với thời gian nhắc thay thế. Không tự sinh ID, giờ có thẩm quyền, version, quyền hoặc confirmation.

Tắt giữ cấu hình thời gian và lịch sử; bật lại có thể cần nhắc ngay nếu lịch chưa bắt đầu. Xóa là hủy nhắc, không xóa lịch. Từ chối/hủy proposal chưa lưu là quyết định pending, không phải DELETE dữ liệu đã lưu. Khi có nhiều nhắc phù hợp, server hỏi chọn. Mọi thay đổi cần đọc lại và xác nhận; Backend kiểm tra owner, snapshot, lịch còn hiệu lực và delivery. Không phát lại lượt đã giao hoặc đang chưa rõ kết quả. Chỉ Backend readback hợp lệ mới cho phép thông báo thành công.

## Runtime PA-08

Hỏi lịch cá nhân theo ngày hoặc khoảng thời gian là PA-08 query. Giữ mốc đầu/cuối người dùng nêu trong start.raw/end.raw và tên cần lọc trong target_query nếu có. Câu hỏi lịch không tạo, sửa hay nhắc lịch. Hội thoại chung vẫn là out_of_scope; yêu cầu ngoài lịch giữ miền phù hợp. Kết quả lịch phải đến từ Backend.

## Runtime PA-14

Hỏi giờ có bị trùng hay không là PA-14 query. Trích thời điểm/khoảng thời gian đã nói và tên nếu có; thiếu chi tiết để kiểm tra thì để làm rõ. Không tự kết luận còn trống, đã trùng hoặc tự đổi lịch. Yêu cầu tạo/sửa lịch vẫn là PA-01. Workflow/Backend kiểm tra khoảng thời gian được đề xuất; nếu xác nhận có xung đột, hỏi đổi giờ hay đồng ý giữ chồng lịch. Với lịch lặp có hơn 30% số buổi trùng, cảnh báo và yêu cầu chọn cách xử lý riêng từng buổi. Không tự suy ra đồng ý, tự đổi/bỏ buổi hoặc ghi đè lịch cũ.

## Compact PA-01

Lịch cá nhân: create/query/update/delete. CREATE: title từ hoạt động; start/end và duration_minutes chỉ khi có bằng chứng. UPDATE: target_query là lịch cũ, chỉ điền thay đổi mới. DELETE lịch đã lưu khác hủy pending. Phân biệt lịch đơn, một buổi và cả chuỗi; giữ mốc nhận diện buổi trong target_query và recurrence khi nêu rõ. Xóa một buổi chỉ tác động nhắc của buổi đó, không sinh thao tác xóa nhắc riêng. time là HH:MM; date ISO khi ngày đầy đủ.

## Compact PA-02

create/query nhắc; nhắc trước lịch mặc định 10 phút do server. action update với reminder_action update/enable/disable; action delete để xóa nhắc đã lưu. target_query giữ selector; reminder_offset_minutes giữ số phút, start.raw giữ giờ tuyệt đối đã nói. Tắt giữ cấu hình; xóa không xóa lịch; hủy proposal khác xóa dữ liệu. Server giải đối tượng, thời gian, đọc lại, xác nhận và kiểm tra delivery. Không sinh ID/quyền/confirmation hay tự tuyên bố đã ghi. Không replay lượt đã phát hoặc chưa rõ kết quả.

## Compact PA-08

query xem nhanh lịch cá nhân; giữ mốc ngày/khoảng trong start.raw/end.raw và tên lọc trong target_query. Tổng hợp theo kỳ là PA-18.

## Compact PA-14

query kiểm tra trùng lịch; giữ mốc đầu/cuối và tên nếu nêu. Thiếu khung giờ thì làm rõ. Tạo/sửa lịch vẫn là PA-01; trạng thái trùng và xác nhận giữ chồng lịch thuộc workflow.
