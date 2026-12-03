# AIVA-IoT — Báo cáo chỉnh sửa tài liệu, lần 2 (02/12/2026)

## Phạm vi
Nguồn: AIVA_IoT_Documents_Final.zip đã gửi trước đó. Bản gốc không bị ghi đè. Bốn workbook Test Case, Test Plan và Final Test Report được giữ nguyên trong lần sửa này theo yêu cầu ưu tiên ngoài kiểm thử. Không truy cập hay thay đổi source code, Git, runtime hoặc Database; những dữ liệu không có căn cứ được đánh dấu chưa xác minh. Đây là bản tài liệu cuối của đợt chỉnh sửa, chưa phải bản nghiệm thu/phê duyệt chính thức.

## Thay đổi
| Tài liệu | Nội dung lần 2 |
|---|---|
| Proposal | Sửa Technology Stack bị ghép, TypeScript Frontend, tham chiếu Streamlit lỗi, 37 bảng thiết kế; Local AI AI-04/AI-19 và OTA ADM-13/DEV-10 là P0 Sprint 4, nghiệm thu có điều kiện; giữ hình lịch sử có chú thích. |
| Product Backlog (Word/Excel) | Giữ 79 mã, 401 giờ, mức ưu tiên và Sprint; chuẩn hóa khoảng trắng/xuống dòng Priority; thêm Release Status cho 79 chức năng, chưa xác minh trạng thái thực tế. |
| User Stories | Bổ sung lịch sử chỉnh sửa, bảo toàn 88 Stories theo baseline. |
| Project Plan | Giải thích 401/1.170/1.350 giờ, làm rõ phạm vi Local AI/OTA, tham chiếu bảng đối chiếu WBS; giữ nguyên phân công và ước lượng gốc. |
| Sprint Backlog | Thêm WBS Reconciliation: 200 đầu việc, 192 liên kết WBS cấp lá đề xuất và 8 chỉ ở cấp nhóm; lưu nội dung/owner/effort của cả hai nguồn, không tự điều chuyển công việc; Actual Status/Actual Effort/Evidence riêng. Chuẩn hóa tên Sprint 2/3 và định dạng giờ. |
| Architecture Design | Loại tutor services, làm rõ Local AI P0 và bổ sung 7 sơ đồ thiết kế: Context, AI_SERVER Module, Firmware Module, Deployment, PA-04/06/08 Sequence. Bổ sung quy trình đo mục tiêu ≤3 giây và 20 thiết bị (mục tiêu, không phải kết quả). Các hình cũ giữ nguyên. |
| Database Design | Bổ sung checklist đối chiếu metadata MySQL chỉ đọc; không thay đổi schema 37 bảng thiết kế. |
| Interface Design | Giữ 56 media gốc, phân biệt generic Web Chat (USR-14/15) và PA-08 schedule summary; bổ sung cách xác nhận screenshot theo release. |
| Code Standard | Giữ quy chuẩn theo mẫu đã làm; làm rõ đây là quy chuẩn đề xuất, cần kiểm tra config repository. |
| Meeting Minutes | Bổ sung danh mục quyết định Sprint 4 cần xác nhận; không tự tạo kết quả họp. |
| Reflection | Bổ sung checklist xác nhận từng thành viên; giữ nội dung lịch sử. |
| RTM | Bổ sung liên kết SB/owner dự kiến theo mô tả cho 79 chức năng; không thay đổi các cột Test Case và trạng thái test. Các liên kết đề xuất cần nhóm rà soát. |
| Deployment Guide | Bổ sung bảng component, port thiết kế, cấu hình theo nhóm, trình tự startup, kiểm tra và xử lý lỗi; không tự đoán lệnh/biến môi trường của release. |

## Kiểm tra kỹ thuật
- 21 file trong gói; bốn Test Case được so sánh byte-for-byte với ZIP trước và đều trùng khớp. Test Plan và Final Test Report không chỉnh sửa.
- Đọc lại 11 DOCX bằng python-docx; toàn bộ media cũ được bảo toàn theo byte. 10 DOCX được sửa đã render ra ảnh trang; kiểm tra trực quan tổng quan/sơ đồ mới ở mức mẫu, chưa kiểm tra thủ công 100% từng trang ở độ phân giải đầy đủ. Mục lục/field cần cập nhật trong Microsoft Word khi mở. Không khẳng định đã xác minh mọi trang trắng hoặc mọi bảng.
- Excel đọc lại được: 79 features; 401 giờ; P0 55, P1 12, P2 7, P0/P1 3, P0 Condition 2; Sprint Backlog 200 dòng, 50/Sprint, 250/285/305/330 giờ, tổng 1.170. Tất cả Actual Status mới là Not verified; Actual Effort để trống.
- Sprint Backlog giữ 1.211 phần tử công thức và 6 drawing parts như bản trước; không phát hiện ô lỗi Excel kiểu error trong XML đã xuất. Chưa xác nhận toàn bộ công thức/biểu đồ sau khi tính lại trong Microsoft Excel.
- WBS Reconciliation: 192 đề xuất liên kết cấp lá, 8 chỉ ánh xạ cấp nhóm; mapping theo mô tả công việc là đề xuất, không phải phân công phê duyệt. Không cộng lặp các giá trị effort cấp lá.

## Nội dung vẫn cần dữ liệu thực tế
1. Xác nhận release commit, công nghệ/kiến trúc thực tế và schema MySQL; kiểm tra các ảnh UI và sơ đồ với release. Các sơ đồ mới là logical design, không phải trace từ code.
2. Nhóm xác nhận mapping 200 đầu việc, owner, số giờ và trạng thái thực tế. Không tự chỉnh kế hoạch hay điền actual giả.
3. Cần manifest, README, env example và cấu hình triển khai thực tế để hoàn thiện lệnh chạy và port. Không công bố secret.
4. Cần biên bản họp, đóng góp và phê duyệt thật; Sprint 4 Review theo kế hoạch 03/12/2026.
5. Benchmark chỉ là mục tiêu/quy trình đề xuất, không có số đo. Không đánh giá test case trong đợt này; các báo cáo kiểm thử trước vẫn còn giới hạn riêng.

## Kết luận
Các mâu thuẫn có căn cứ từ tài liệu đã được xử lý thêm, ưu tiên giữ dữ liệu gốc và tách rõ kế hoạch, phạm vi, thiết kế, trạng thái triển khai. Các nội dung phụ thuộc source code, Database, hardware, thời gian thực tế và phê duyệt chưa thể được xác nhận từ ZIP. Bản gốc vẫn nguyên vẹn.
