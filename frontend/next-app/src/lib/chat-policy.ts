import { rows, object } from './contracts';
export function chatErrorMessage(error: unknown): string {
    const e = error as {code?: string; message?: string};
    const code=e?.code || e?.message;
    if(code==='AI_PIPELINE_UNAVAILABLE') return 'Chưa xác định được kết quả từ AI Server. Hãy kiểm tra lịch sử trước khi gửi lại.';
    if(code==='AI_INFERENCE_UNAVAILABLE') return 'AI chưa trả được câu trả lời hoàn chỉnh. Bạn có thể thử lại sau.';
    if(code==='AI_INTERPRETATION_FAILED') return 'AIVA chưa hiểu rõ yêu cầu. Bạn hãy diễn đạt lại nội dung cần hỗ trợ.';
    if(code==='AI_SCHEDULE_UNAVAILABLE') return 'Chưa đọc được lịch từ hệ thống. Bạn có thể thử lại sau; chưa có kết quả lịch được xác nhận.';
    if(code==='CHAT_REQUEST_PENDING_OR_UNKNOWN') return 'Yêu cầu trước chưa xác định được kết quả. Hãy kiểm tra lịch sử; không gửi lại liên tục.';
    if(code==='CHAT_REQUEST_FAILED'||code==='AI_REQUEST_REJECTED') return 'Yêu cầu trước đã thất bại. Bạn có thể gửi lại bằng một lượt mới.';
    return e?.message || 'Không thể gửi tin nhắn.';
}
const SCHEDULE_LINE=/\d{1,2}(?::\d{2}|\s*(?:h|giờ)(?![\p{L}]))|\d{1,2}\/\d{1,2}|(?:thứ (?:hai|ba|tư|năm|sáu|bảy|\d)|chủ nhật|(?:ngày|tuần|buổi|bước) \d+|buổi (?:sáng|trưa|chiều|tối))(?![\p{L}])/iu;
/** Only replies that carry a schedule or steps can be turned into a draft. */
export function canDraftFrom(content: string) {
    const text=content.trim();
    // A read of the saved calendar is already stored, so it must not offer to save it again.
    if(/(?:^|[\s,.])bạn (?:có|không có|chưa có) (?:\d+ )?(?:lịch|sự kiện|kế hoạch)/iu.test(text.split('\n')[0]))return false;
    const lines=text.split('\n').filter(line=>SCHEDULE_LINE.test(line)).length;
    return lines>1 || (lines===1 && !text.endsWith('?'));
}
export function conversationAccess(value: unknown) {
    const row=object(value);
    const source=row.source==='fixture'||String(row.title??'').startsWith('[FIXTURE]')?'fixture':String(row.channel??'').toLowerCase()==='web'&&row.device_id===null?'website':'xiaozhi';
    return {source,webEligible:source==='website',label:source==='website'?'Website':source==='fixture'?'Kiểm thử':'Xiaozhi',
        reason:source==='website'?'':source==='fixture'?'Hội thoại kiểm thử chỉ được xem lịch sử. Hãy chọn Cuộc trò chuyện mới.':'Hội thoại Xiaozhi chỉ được xem tại Website. Hãy chọn Cuộc trò chuyện mới để gửi tin nhắn.'};
}
export function providerForChat(catalogue: unknown, providerId: string | undefined) {
    const list = rows(catalogue);
    if (providerId !== undefined && providerId !== '') {
        if (!/^[1-9]\d*$/.test(providerId))
            throw new Error('BLOCKED: Quản trị viên chưa cấu hình provider cho Chat.');
        const provider = list.find(p => String(p.id) === providerId && p.is_enabled === true);
        if (!provider)
            throw new Error('BLOCKED: Provider do quản trị viên cấu hình chưa khả dụng.');
        return provider;
    }
    const enabled = list.filter(p => p.is_enabled === true && ['LOCAL', 'GEMINI', 'OPENAI'].includes(String(p.code)));
    if (enabled.length === 1) return enabled[0];
    throw new Error('BLOCKED: Quản trị viên chưa cấu hình provider cho Chat.');
}
export function requireSystemScope(provider: Record<string, unknown>, profile: unknown) { if (provider.code !== 'LOCAL' && object(profile).credentialScope !== 'SYSTEM')
    throw new Error('BLOCKED: Backend chưa cấp SYSTEM credential scope cho tài khoản. Chat không sử dụng Personal API Key.'); }
