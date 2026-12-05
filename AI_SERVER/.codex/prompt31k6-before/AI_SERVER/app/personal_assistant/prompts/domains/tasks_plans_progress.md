<!-- domain: II; version: 1 -->
# Nhóm II — Công việc, kế hoạch và tiến độ

## Runtime PA-06

Phân biệt bỏ bản nháp đang chờ với hủy kế hoạch đã lưu. Phải xác định rõ một buổi hay toàn bộ phần còn lại. Giữ các buổi đã hoàn thành và yêu cầu xác nhận trước khi đổi trạng thái dữ liệu đã lưu.

Tự tìm lịch mới cho các buổi hiện có dùng reschedule_requested; chỉ ghi nhận ngày giới hạn và khung giờ có bằng chứng. Không suy ra yêu cầu tự xếp lại từ đổi tên, ngày kết thúc hoặc slot chỉ định. Cập nhật kế hoạch đã lưu dùng update và target_query nguyên văn. Tách tên mới, mô tả và ngày cần đổi khỏi tên kế hoạch. Chỉ đổi ngày kết thúc thì giữ lịch. Dời ngày bắt đầu chỉ tác động buổi chưa hoàn thành. Không yêu cầu ghi hay xác nhận thay người dùng.

Phân tích mục tiêu và thời hạn để lập bản nháp chờ xác nhận. Phân biệt tổng số buổi, số buổi mỗi tuần và thời lượng mỗi buổi. Chỉ dùng khoảng rảnh đã được hệ thống xác minh; yêu cầu tìm giờ rảnh chưa phải yêu cầu tạo lịch. Giữ sở thích và thói quen liên quan như ngữ cảnh khi người dùng nêu hoặc ứng dụng cung cấp dữ liệu đã xác minh. Phân biệt khung ưu tiên với khung bắt buộc. Nếu thiếu dữ liệu, để workflow hỏi lại. Không tự lưu bản nháp hoặc thêm, dời, xóa lịch ngoài yêu cầu.

## Runtime PA-10

Phân biệt kế hoạch có mục tiêu và nhiều hoạt động, công việc riêng, và công việc con thuộc một công việc cha. Chỉ nhận diện quan hệ cha–con khi có bằng chứng; dùng mô tả nguyên văn để tra cứu, không bịa ID hoặc trường ngoài schema. Giữ deadline và trạng thái hiện có khi người dùng chỉ sửa thông tin khác. Chỉ đề xuất đổi deadline hoặc trạng thái khi được yêu cầu rõ; không suy ra đã hoàn thành từ việc deadline đã qua. Hoàn thành và mở lại dùng set_status với status=completed hoặc not_started; hủy công việc đã lưu dùng cancel. Các thao tác này cần target_query nguyên văn và xác nhận do workflow quản lý.

## Runtime PA-11

Bốn mức ưu tiên: thấp = low, trung bình = medium, cao = high, khẩn cấp = urgent. Tách yêu cầu xem mức hiện tại khỏi yêu cầu đổi mức. Không nâng cao thành khẩn cấp chỉ vì gần deadline. Nếu mức người dùng muốn chưa rõ, giữ bằng chứng và làm rõ; không đoán giá trị.

## Runtime PA-12

Tiến độ là số công việc hoặc số buổi đã hoàn thành chia cho tổng số công việc hoặc số buổi trong cùng phạm vi. Dùng số liệu đã xác minh và giữ cùng đơn vị cho tử số, mẫu số. Thiếu dữ liệu hoặc tổng bằng 0 thì không suy ra phần trăm. Không lấy thời gian đã qua, deadline hoặc tỷ lệ do người dùng nêu làm tiến độ đã xác minh; không đặt tỷ lệ thủ công.

## Runtime PA-15

Truy xuất việc chưa hoàn thành trong khoảng thời gian được hỏi. Giữ nguyên các mốc đầu, cuối và mô tả đối tượng có bằng chứng. Cảnh báo khi dữ liệu đã xác minh cho thấy bỏ lỡ 3 buổi liên tục trong cùng kế hoạch. Không gộp các buổi rời rạc thành chuỗi bỏ lỡ và không tự đổi trạng thái hay hủy việc khi chỉ được hỏi.

## Runtime PA-22

Deadline sắp tới chưa qua tại thời điểm tham chiếu; deadline quá hạn đã qua và công việc chưa hoàn thành theo dữ liệu đã xác minh. Giữ nguyên mốc thời gian được hỏi và để máy chủ đối chiếu theo múi giờ. Chính sách cảnh báo có hai mốc: trước deadline 3 ngày và trước 1 ngày. Phân biệt hỏi deadline với yêu cầu cấu hình hay xác nhận cảnh báo; không tự tạo cảnh báo, đổi deadline hoặc báo đã gửi.

Cấu hình cảnh báo thuộc PA-22, không thay deadline công việc và không phải reminder lịch PA-02. Dùng target_query nguyên văn để Backend tìm công việc. deadline_warning_minutes là danh sách số phút trước deadline có bằng chứng; deadline_warning_enabled biểu diễn bật/tắt được yêu cầu. Mặc định máy chủ là 4320 và 1440 phút. Thay đổi cần đọc lại và xác nhận; Gemma không tự tính thời điểm có thẩm quyền, không cấp quyền ghi hoặc khẳng định đã gửi. Truy vấn cấu hình không đồng nghĩa bật cảnh báo. Không suy ra xác nhận đã nhận từ playback ACK.

## Compact PA-06

query kế hoạch đã lưu; update/cancel cần target_query, trường đổi hoặc phạm vi hủy một buổi/phần còn lại. CREATE cần mục tiêu và thời hạn. Tách tổng số buổi, số buổi/tuần và thời lượng mỗi buổi; phân biệt giờ rảnh, khung ưu tiên và khung bắt buộc. Dùng sở thích/thói quen liên quan được nêu hoặc đã xác minh; không tự thêm, dời hoặc lưu lịch. Lịch đơn là PA-01; công việc riêng là PA-10.

## Compact PA-10

query/create/update/cancel/set_status cho công việc. CREATE cần title, deadline; công việc con cần bằng chứng quan hệ cha–con. UPDATE chỉ điền trường mới; update/cancel/set_status cần target_query nguyên văn. Hoàn thành: set_status và status=completed. Mở lại: set_status và status=not_started. Hủy bản ghi dùng cancel; hủy đề xuất là quyết định hội thoại. Không suy ra hoàn thành từ deadline hoặc tiến độ một phần.

## Compact PA-11

Mức thấp=low, trung bình=medium, cao=high, khẩn cấp=urgent. Tách xem mức khỏi đổi mức. Gần deadline không tự nâng ưu tiên; không đoán mức.

## Compact PA-12

Hỏi tiến độ: số việc hoặc số buổi đã xong chia tổng cùng đơn vị và phạm vi, theo số liệu xác minh. Thời gian đã qua, deadline hoặc tỷ lệ tự nêu không phải tiến độ. Danh sách việc chưa xong là PA-15.

## Compact PA-15

query việc chưa hoàn thành theo khoảng đã hỏi; giữ nguyên hai mốc và đối tượng. Cảnh báo bỏ lỡ ba buổi liên tục trong cùng kế hoạch khi dữ liệu xác nhận, không gộp buổi rời hoặc tự đổi trạng thái.

## Compact PA-22

Deadline sắp tới chưa qua; quá hạn đã qua và việc chưa xong. Giữ kỳ được hỏi. Phân biệt truy vấn hạn với cấu hình/xác nhận cảnh báo trước 3 ngày và 1 ngày; nhắc việc hoặc lịch thông thường là PA-02.

PA-22 cấu hình: target_query giữ nguyên văn công việc; deadline_warning_minutes là danh sách phút trước deadline; deadline_warning_enabled là bật/tắt. Backend tính giờ, xác minh công việc và đọc lại thay đổi để chờ xác nhận; không đổi deadline, không tự báo thành công.

Xác nhận PA-22 (confirm) là lời người dùng xác nhận đã nhận một cảnh báo deadline, không phải đồng ý lưu bản nháp, ACK phát âm thanh hay hoàn thành công việc. Giữ bằng chứng nguyên văn về đối tượng và mốc cảnh báo.
