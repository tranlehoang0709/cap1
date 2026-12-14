import { z } from 'zod';
import { authenticate, BackendError, checkOrigin, destroySession, errorResponse, readBody, upstream } from '@/lib/server/backend';
import { resolveOperation } from '@/lib/operations';
import { chatReply, object, rows } from '@/lib/contracts';
import { providerForChat, requireSystemScope } from '@/lib/chat-policy';
import { validateBody, sanitizeResponse, assertAcknowledged, filterSystemSettings } from '@/lib/validation';
export const runtime = 'nodejs';
export async function POST(req: Request) {
    try {
        checkOrigin(req);
        const input = z.object({ operation: z.string(), params: z.record(z.string(), z.unknown()).optional(), body: z.record(z.string(), z.unknown()).optional(), query: z.record(z.string(), z.string()).optional(), idempotencyKey: z.string().optional() }).strict().parse(await readBody(req));
        const { session, user } = await authenticate();
        let op;
        try {
            op = resolveOperation(input.operation, user.role, input.params);
        }
        catch (e) {
            throw new BackendError(e instanceof Error && (e.message === 'FORBIDDEN' || e.message === 'FORBIDDEN_SETTING_KEY') ? 403 : 400, 'Thao tác không được phép.');
        }
        let body: Record<string, unknown> | undefined = op.method === 'GET' ? undefined : input.body || {};
        if (body && Object.keys(body).some(k => !(op.fields || []).includes(k)))
            throw new BackendError(400, 'Trường dữ liệu không được phép.');
        if (body)
            body = validateBody(input.operation, body);
        if (input.operation === 'assistantSave') {
            const old = object(await upstream('/ai/profile', 'GET', undefined, session.access));
            body = { ...body, preferred_provider_id: old.preferred_provider_id ?? null, preferred_llm_model_id: old.preferred_llm_model_id ?? null };
        }
        if (input.operation === 'chat' || input.operation === 'chatReadiness') {
            try {
                if (input.operation === 'chatReadiness') {
                    const catalogue = await upstream('/ai/providers', 'GET', undefined, session.access);
                    let profile: Record<string, unknown> = {};
                    try {
                        profile = object(await upstream('/ai/profile', 'GET', undefined, session.access));
                    }
                    catch {
                        profile = {};
                    }
                    const list = rows(catalogue);
                    const envProviderId = process.env.AIVA_CHAT_PROVIDER_ID?.trim();
                    const preferredProviderId = profile.preferred_provider_id !== undefined && profile.preferred_provider_id !== null
                        ? String(profile.preferred_provider_id)
                        : undefined;
                    const localEnabled = list.find(p => p.is_enabled === true && String(p.code) === 'LOCAL');
                    const selected = (envProviderId ? providerForChat(catalogue, envProviderId) : undefined)
                        ?? localEnabled
                        ?? (preferredProviderId ? list.find(p => String(p.id) === preferredProviderId && p.is_enabled === true) : undefined)
                        ?? providerForChat(catalogue, undefined);
                    const capability=object(await upstream('/ai/chat-capability?provider_id='+encodeURIComponent(String(selected.id)), 'GET', undefined,session.access));
                    requireSystemScope(selected, capability);
                    return Response.json({
                        configured: true,
                        provider: {
                            id: String(selected.id ?? ''),
                            code: String(selected.code),
                            name: String(selected.display_name ?? selected.name ?? selected.code),
                        },
                    }, { headers: { 'Cache-Control': 'no-store' } });
                }
                const rawConvId = body?.conversation_id;
                const conversationId = rawConvId !== undefined && rawConvId !== null && String(rawConvId).trim() !== ''
                    ? z.string().regex(/^[1-9]\d{0,18}$/).parse(String(rawConvId).trim())
                    : undefined;
                body = {
                    content: z.string().trim().min(1).max(16000).parse(body?.content),
                    ...(conversationId ? { conversation_id: conversationId } : {}),
                    ...(body?.request_id?{request_id:z.string().regex(/^[a-zA-Z0-9_-]{16,80}$/).parse(body.request_id)}:{}),
                };
            }
            catch (e) {
                if (e instanceof Error && e.message.startsWith('BLOCKED:'))
                    throw new BackendError(409, e.message);
                throw e;
            }
        }
        const query = new URLSearchParams();
        for (const [key, v] of Object.entries(input.query || {})) {
            if (!op.query?.includes(key))
                throw new BackendError(400, 'Bộ lọc không được hỗ trợ.');
            query.set(key, v);
        }
        const headers: Record<string, string> = {};
        if (input.operation === 'revoke') {
            if (!input.idempotencyKey || !/^[A-Za-z0-9_-]{16,128}$/.test(input.idempotencyKey))
                throw new BackendError(400, 'Thiếu mã thao tác an toàn.');
            headers['Idempotency-Key'] = input.idempotencyKey;
        }
        if (input.operation === 'chat' && req.headers.get('accept') === 'application/x-ndjson')
            headers.Accept = 'application/x-ndjson';
        const result = await upstream(op.path + (query.size ? '?' + query.toString() : ''), op.method, body, session.access, headers);
        if (input.operation === 'chat' && result instanceof Response && result.body) {
            let buffer = '';
            const encoder = new TextEncoder();
            const stream = result.body.pipeThrough(new TextDecoderStream()).pipeThrough(new TransformStream({
                transform(chunk, controller) {
                    const lines = (buffer + chunk).split('\n');
                    buffer = lines.pop()!;
                    if (buffer.length > 64000) throw new Error('Invalid frame');
                    for (const line of lines) {
                        const frame = JSON.parse(line);
                        const safe = typeof frame.delta === 'string' ? { delta: frame.delta } :
                            frame.done ? { done: chatReply.parse(frame.done) } : { error: true };
                        controller.enqueue(encoder.encode(JSON.stringify(sanitizeResponse(safe)) + '\n'));
                    }
                },
            }));
            return new Response(stream, {headers:{'Content-Type':'application/x-ndjson','Cache-Control':'no-store'}});
        }
        if(op.method!=='GET'){try{assertAcknowledged(result);}catch{throw new BackendError(502,'Backend chưa xác nhận thao tác. Kiểm tra kết quả trước khi thử lại.');}}
        if (['conversation', 'conversationRename', 'conversationClose', 'conversationResume'].includes(input.operation) && object(result).user_id !== undefined && String(object(result).user_id) !== user.id)
            throw new BackendError(403, 'Hội thoại không thuộc tài khoản hiện tại.');
        if (
            ['personalTaskDetail', 'personalPlanDetail', 'personalEventDetail', 'personalReminderDetail', 'personalMemoryDetail'].includes(input.operation) &&
            object(result).user_id !== undefined &&
            String(object(result).user_id) !== user.id
        )
            throw new BackendError(403, 'Dữ liệu cá nhân không thuộc tài khoản hiện tại.');
        if (input.operation === 'password')
            await destroySession();
        const data = input.operation === 'chat' ? chatReply.parse(result) : input.operation === 'settings' ? filterSystemSettings(result) : result;
        // Strip verification tokens and unexpected secret fields recursively from responses.
        return Response.json(sanitizeResponse(data), { headers: { 'Cache-Control': 'no-store' } });
    }
    catch (e) {
        if (e instanceof z.ZodError)
            return Response.json({ message: 'Dữ liệu không hợp lệ.' }, { status: 400 });
        return errorResponse(e);
    }
}
