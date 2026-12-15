import test from 'node:test';
import assert from 'node:assert/strict';
import { chatErrorMessage } from '../src/lib/chat-policy';
test('chat errors distinguish semantic, calendar and uncertain results',()=>{
 assert.match(chatErrorMessage({code:'AI_INTERPRETATION_FAILED'}),/diễn đạt lại/);
 assert.match(chatErrorMessage({code:'AI_SCHEDULE_UNAVAILABLE'}),/Chưa đọc được lịch/);
 assert.match(chatErrorMessage({code:'AI_INFERENCE_UNAVAILABLE'}),/chưa trả được câu trả lời hoàn chỉnh/);
 assert.match(chatErrorMessage({code:'CHAT_REQUEST_PENDING_OR_UNKNOWN'}),/không gửi lại liên tục/);
 assert.match(chatErrorMessage({code:'CHAT_REQUEST_FAILED'}),/lượt mới/);
 assert.equal(chatErrorMessage(new Error('Phiên đăng nhập hết hạn.')),'Phiên đăng nhập hết hạn.');
});
