# Phương thức test giọng nói mô phỏng (B580)

Tài liệu ghi cách chạy từng ca mô phỏng giọng nói trên PC B580, các ví dụ ngữ cảnh và các lỗi đã sửa bằng cách này (12–16/12/2026).

## 1. Thành phần

| Thành phần | Vị trí | Vai trò |
|---|---|---|
| Bộ chạy ca | `scratchpad/free/run.cjs` (laptop, chạy từ thư mục `BE`) | Đọc danh sách ca, chạy lần lượt, chụp DB trước/sau, chấm kết quả |
| File ca | `cases*.cjs` cùng thư mục | Mỗi ca: `id`, `expect`, `say[]` |
| Robot giả lập | `F:\codecapstone\aiva-sim\aiva_sim_robot.py` (PC) | Đọc câu bằng Piper → Opus → gửi qua `/ws/robot` như bo mạch thật |
| Robot chờ nhắc | `C:\Users\thmze\aiva-sim\idle_listen.py` (PC) | Mở phiên, đứng yên, nhận và xác nhận phát nhắc nhở (`aiva_notify_ack_v1`) |
| Nghe lại âm thanh | `C:\Users\thmze\aiva-sim\stt_notify.py` (PC) | Chạy STT trên âm thanh robot nhận được |
| Bản sao code để test | `F:\codecapstone\aiva-rw` (PC) | pytest và tái hiện lỗi, không đụng server thật |

Thiết bị giả lập gắn với **người dùng thử nghiệm 2**. Bo mạch thật ST7789 gắn với người dùng 4 và không được dùng trong ca tự động.

## 2. Một ca chạy như thế nào

1. `run.cjs` kiểm tra PC không có chương trình robot khác đang chạy (`free_busy.ps1`); có thì dừng.
2. Chụp các bảng của người dùng 2: `personal_events`, `personal_tasks`, `personal_plans`, `personal_reminders`, `personal_memories`, `ai_profiles`, `privacy_preferences`.
3. Ghi các câu của ca vào `f_<id>.txt`, chép sang PC.
4. Chạy `aiva_sim_robot.py`: mỗi câu được Piper đọc thành giọng, mã hóa Opus 16 kHz/60 ms, gửi qua WSS, chờ robot trả lời và xác nhận phát xong.
5. Đi qua đúng đường thật: Gateway → AI_SERVER (STT PhoWhisper → luồng nghiệp vụ/Gemma → Piper) → Backend → MySQL `aiva_iot`.
6. Chụp DB lần nữa, so sánh, đọc hội thoại từ bảng `messages`.
7. Chấm và ghi một dòng vào `results.jsonl`.

Lệnh chạy:

```
cd C:\cap1\tichhopv9\BE
CASES=<đường dẫn cases.cjs> node <scratchpad>/free/run.cjs <số phút tối đa> <số ca tối đa>
```

Ca đã có trong `results.jsonl` được bỏ qua; muốn chạy lại thì đổi `id`.

## 3. Cách chấm

| `expect` | Ý nghĩa | PASS khi |
|---|---|---|
| `none` | Không được đổi DB | Không đổi DB, không có câu đề xuất hay câu nghiệp vụ |
| `noexec` | Không được ghi | Không đổi DB |
| `read` | Câu hỏi tra cứu | Không đổi DB, kết quả để người đọc duyệt (`REVIEW`) |
| `create:<bảng>` | Phải tạo dòng | Có dòng mới trong bảng |
| `update:<bảng>` | Phải sửa/xóa dòng | Có dòng thay đổi trong bảng |

Ngoài ra còn `SUSPECT` (`expect: none` nhưng có câu đề xuất/nghiệp vụ — cần đọc từng lượt) và `ERROR` (lỗi kết nối, không có hội thoại). Ba `ERROR` liên tiếp thì dừng.

`SUSPECT` và `REVIEW` luôn phải đọc hội thoại bằng mắt. Ví dụ nv2 bị chấm `SUSPECT` nhưng đọc lại thì đúng cả ba lượt.

Sau ca `none`/`noexec` mà câu cuối còn bản nháp mở, bộ chạy tự nói "Hủy đi" để bản nháp không lan sang ca sau.

## 4. Mức bằng chứng

| Mức | Nghĩa |
|---|---|
| PASS_TEST | pytest trên bản sao code |
| PASS_INTEGRATION | Robot giả lập qua server thật, có đọc lại DB |
| Device E2E | Bo mạch thật, có xác nhận phát và đọc lại DB |

Câu trợ lý nói "đã lưu" không phải bằng chứng. Chỉ dòng trong DB mới là bằng chứng.

## 5. Ví dụ ngữ cảnh

| Nhóm | Ví dụ câu |
|---|---|
| Tạo lịch đủ ý | "Tạo lịch đi nha sĩ ngày 28 tháng 12 lúc 9 giờ sáng." |
| Trả lời tên lịch | "Là lịch đi ngủ." / "Tên là đi ngủ." / "Đặt tên là đi ngủ." |
| Trả lời giờ kết thúc | "Vào lúc 3 giờ." / "Đến 8 giờ sáng." / "Chắc tầm một tiếng thôi." |
| Giờ có phút | "…lúc 2 giờ 26 phút sáng hôm nay." |
| Từ thừa do STT | "…sáng **ở** hôm nay", "Ngày mai **nhạc**", "Thôi khỏi **nhá**" |
| STT nghe sai từ khóa | "Ngày mai mình có **luật** gì không" (lịch), "…có lịch **chị** không" (gì) |
| Xác nhận | "Ok." / "Xác nhận." / "Đồng ý lưu dù trùng." |
| Từ chối, hoãn | "Thôi để sau đi." / "Thôi khỏi nhắc." / "Để sau nha." |
| Nhắc nhở thiếu ngày | "Nhắc mình gọi cho ba lúc 8 giờ tối." → "Ngày mai nha." |
| Kế hoạch | "Kế hoạch của mình tiến độ sao rồi." |
| Trí nhớ | "Sở thích của tôi là gì." |
| Hỏi lịch | "Ngày mai mình có lịch gì không." |

Ví dụ một file ca:

```js
module.exports = [
  {id:'nv1', expect:'none', say:['Tạo lịch đi siêu thị ngày 30 tháng 12 lúc 4 giờ chiều.', 'Chắc tầm một tiếng thôi.', 'Thôi để sau đi.']},
  {id:'nv2', expect:'none', say:['Nhắc mình gọi cho ba lúc 8 giờ tối.', 'Ngày mai nha.', 'Thôi khỏi nhắc.']},
  {id:'d1s', expect:'create:personal_events', say:['Tạo lịch đi nha sĩ ngày 28 tháng 12 lúc 9 giờ sáng.', 'Một tiếng.', 'Đồng ý lưu dù trùng.']},
];
```

## 6. Vòng sửa lỗi

1. Đọc `results.jsonl` và log `ai_server.log` trên PC theo `turn_ref`.
2. Tái hiện câu hỏng trên `F:\codecapstone\aiva-rw` bằng script nhỏ gọi `CalendarVoiceWorkflow.handle` / `handle_local_voice_transcript` với đồng hồ cố định.
3. Sửa trong luồng có sẵn; thêm test vào file test có sẵn (không tạo file test mới). Test phải hỏng trên code cũ, qua trên code mới.
4. Chạy bộ test đầy đủ trên bản sao (bỏ `tests/test_lan_bootstrap.py`); mốc hiện tại là 63 failed / 7 errors, không được thêm lỗi.
5. Lưu bản trên PC vào `.git/aiva-local-patches/<tên>/pc-before-N/`, scp file mới, so SHA256, `b580_stack.py stop` rồi `start`, chờ `/ready` = READY.
6. Chạy lại ca hỏng với `id` mới; ghi kết quả vào `LOCAL_INTEGRATION_STATE.md`.

## 7. Các lỗi đã sửa bằng phương thức này

| Câu người dùng | Lỗi | Sửa (`AI_SERVER/app/...`) | Bằng chứng |
|---|---|---|---|
| "Tạo lịch đi nha sĩ ngày 28/12 lúc 9 giờ sáng" | Hỏi lại tên lịch | `calendar_voice._apply_calendar_patch`: lấy tên parser tách từ lệnh tạo khi Gemma bỏ trống | Lịch 82 (integration) |
| Lượt 2 của d1 | NameError `turn_chain` | `live_local`: gán `turn_chain` trước các nhánh trả lời sớm | d1r/d1s |
| "Chất tầm 1 tiếng thôi" | Không hiểu thời lượng | `calendar_voice._DURATION_ANSWER`: nhận từ rào đón | nv1 |
| "Thôi để sau đi" | Không dừng bản nháp | `live_local`: `is_spoken_decline` → REJECT | nv1 |
| "Nhắc mình gọi cho ba lúc 8 giờ tối" | Trả lời câu mẫu, bỏ qua câu hỏi ngày | `live_local` + `reminder_voice.standalone_for_turn` | nv2b |
| "Kế hoạch của mình tiến độ sao rồi" | Đọc nhầm "xong", nhãn tiếng Anh | `planning_voice`: nhãn tiếng Việt, đọc mọi kế hoạch | nv3 |
| Câu nghiệp vụ nói lại | Đọc nguyên văn câu mẫu | `llm.reword_verified_reply`: Gemma nói lại, kiểm số/câu hỏi/đã-chưa | 67/109 câu được nói lại |
| "Ngày mai mình có luật gì không" | Tìm lịch tên "luật", câu mẫu | `calendar_voice._read_schedule`: tên không khớp trong ≤7 ngày thì đọc cả ngày | Bo mạch, 16/12 |
| "Vào lúc 3 giờ (sáng)" khi hỏi giờ kết thúc | Ghi đè giờ bắt đầu | `calendar_voice._UNTIL_ANSWER`: nhận "vào (lúc)" | Test |
| "2 giờ 26 phút sáng ở hôm nay" | Mất tên, kết thúc 2:52 | `calendar_voice._parse`: bỏ "ở" thừa; phút của mốc giờ không là thời lượng | Test, chờ thử bo mạch |
| Kế hoạch chậm ≥30% | Chưa có nhắc | BE `planBehind`/`syncBehindPlanAlerts` (PA-12) | Nhắc 202–204, robot giả lập đọc ra |
| Câu trả lời không lưu lịch sử | Log thiếu nguyên nhân | `orchestrator`: ghi `error_code`/`http_status`/`reason` | Chờ lỗi lặp lại |

## 8. Giới hạn

- Một phiên robot một lúc; không chạy khi bo mạch đang dùng.
- Ca có xác nhận lưu tạo dữ liệu thật cho người dùng 2; ghi lại id để duyệt xóa, không tự xóa.
- Giọng Piper sạch hơn giọng người; lỗi STT trên bo mạch thật (như "luật", "chị") phải thêm thủ công vào ca.
- Robot giả lập không phải bằng chứng phần cứng.
