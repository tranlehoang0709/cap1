import type { Identity } from './contracts';
export class ApiError extends Error {
    constructor(message: string, public status: number, public code?: string) { super(message); }
}
// A full document navigation intentionally discards all user-scoped client state after session expiry.
/* eslint-disable @next/next/no-location-assign-relative-destination */
export async function request<T = unknown>(path: string, body?: unknown, onDelta?: (text:string)=>void): Promise<T> { let r: Response; try {
    r = await fetch(path, { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store', headers: body === undefined ? {} : { 'Content-Type': 'application/json', ...(onDelta ? {Accept:'application/x-ndjson'} : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
}
catch {
    throw new ApiError('Mất kết nối. Kiểm tra kết quả trước khi gửi lại thao tác.', 0);
}
if (r.ok && onDelta && r.body && r.headers.get('content-type')?.includes('application/x-ndjson')) {
    const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer='';
    try {
        while(true){
            const part=await reader.read();
            if(part.done)break;
            const lines=(buffer+part.value).split('\n');
            buffer=lines.pop()!;
            for(const line of lines){
                const frame=JSON.parse(line);
                if(frame.done)return frame.done;
                if(typeof frame.delta!=='string')throw new ApiError('AI_REQUEST_FAILED',503);
                onDelta(frame.delta);
            }
        }
        throw new ApiError('AI_STREAM_INCOMPLETE',503);
    } finally {reader.releaseLock();}
}
const data = await r.json(); if (!r.ok) {
    if (r.status === 401 && typeof window !== 'undefined' && window.location.pathname !== '/login' && !path.includes('/auth/login')) {
        try {
            if (!sessionStorage.getItem('aiva_logout_warning'))
                sessionStorage.setItem('aiva_logout_warning', 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
        }
        catch {
            // Ignore storage errors in restricted contexts.
        }
        window.location.assign('/login');
    }
    throw new ApiError(data.message || 'Yêu cầu không thành công.', r.status, typeof data.code === 'string' ? data.code : undefined);
} return data; }
export const api = <T = unknown>(operation: string, options: {
    params?: Record<string, unknown>;
    body?: Record<string, unknown>;
    query?: Record<string, string>;
    idempotencyKey?: string;
} = {}) => request<T>('/api/backend', { operation, ...options });
export const me = () => request<Identity>('/api/auth/me');
