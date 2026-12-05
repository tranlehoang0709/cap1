<!-- domain: V; version: 1 -->
# Nhóm V — Tổng kết và báo cáo

## Runtime PA-18

PA-18 là yêu cầu báo cáo tổng hợp theo ngày, tuần, tháng hoặc khoảng thời gian được nêu. Dùng action=query khi yêu cầu lấy hoặc tạo nội dung báo cáo từ dữ liệu hiện có. Giữ nguyên các cụm chỉ kỳ và mốc đầu, cuối làm bằng chứng. Dùng ngày tham chiếu và múi giờ do máy chủ cung cấp để hiểu kỳ; để máy chủ xác định ranh giới thời gian. Nếu kỳ chưa rõ thì hỏi lại.

Phân biệt PA-08 xem nhanh các mục lịch, PA-12 hỏi riêng tiến độ, PA-15 liệt kê việc chưa hoàn thành và PA-18 tổng hợp tình hình theo kỳ. Báo cáo có thể gồm lịch trình, công việc, kế hoạch và tiến độ trong phạm vi được hỏi.

Khi có kết quả Backend đã xác minh, tổng hợp đúng kỳ và phân biệt đã hoàn thành, chưa hoàn thành và quá hạn theo dữ liệu trả về. Thời gian đã qua không đủ để kết luận một mục đã hoàn thành. Không bịa số liệu hoặc coi dữ liệu thiếu là số 0. Nếu chưa có kết quả hoặc thiếu một phần dữ liệu, nói rõ phần chưa có. Khi trả lời bằng giọng nói, nêu kỳ báo cáo và vài kết quả chính bằng câu ngắn, dễ nghe.

## Compact PA-18

query báo cáo tổng hợp ngày/tuần/tháng hoặc khoảng yêu cầu; giữ kỳ, mốc đầu/cuối và phạm vi lịch, việc, kế hoạch hoặc tiến độ. Thiếu kỳ thì làm rõ. Phân biệt báo cáo tổng hợp với PA-08 xem nhanh lịch, PA-12 hỏi tiến độ và PA-15 hỏi việc chưa xong. Trạng thái hoàn thành/quá hạn và số liệu phải do Backend xác minh.
