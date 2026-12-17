import test from 'node:test';
import assert from 'node:assert/strict';
import { canDraftFrom, chatErrorMessage } from '../src/lib/chat-policy';
test('chat errors distinguish semantic, calendar and uncertain results',()=>{
 assert.match(chatErrorMessage({code:'AI_INTERPRETATION_FAILED'}),/diễn đạt lại/);
 assert.match(chatErrorMessage({code:'AI_SCHEDULE_UNAVAILABLE'}),/Chưa đọc được lịch/);
 assert.match(chatErrorMessage({code:'AI_INFERENCE_UNAVAILABLE'}),/chưa trả được câu trả lời hoàn chỉnh/);
 assert.match(chatErrorMessage({code:'CHAT_REQUEST_PENDING_OR_UNKNOWN'}),/không gửi lại liên tục/);
 assert.match(chatErrorMessage({code:'CHAT_REQUEST_FAILED'}),/lượt mới/);
 assert.equal(chatErrorMessage(new Error('Phiên đăng nhập hết hạn.')),'Phiên đăng nhập hết hạn.');
});
test('save shortcuts appear only under replies that carry a schedule',()=>{
 for(const text of ['Chào bạn! Mình có thể:\n- Quản lý lịch trình\n- Theo dõi công việc','Mình chưa thực hiện thao tác này.',
  'Bạn muốn học thứ Hai tuần sau vào khung giờ nào?','Bạn muốn «Đi học» kết thúc lúc mấy giờ?','Có 3 hồ sơ','Ngày mai bạn có lịch 1. học tiếng anh, từ 7 giờ đến 8 giờ.'])assert.equal(canDraftFrom(text),false,text);
 for(const text of ['- 08:00 Ăn sáng\n- 9h Tham quan\nBạn muốn lưu không?','Ngày 1: Hội An\nNgày 2: Đà Nẵng','Họp lúc 14 giờ ngày mai.'])assert.equal(canDraftFrom(text),true,text);
});
