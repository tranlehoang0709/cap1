import type { Identity } from './contracts';
export class ApiError extends Error {
    constructor(message: string, public status: number, public code?: string, public retryAfter?: string) { super(message); }
}

const READ_OPERATIONS = new Set([
    'robots', 'robot', 'pairingRequests', 'assistant', 'conversations', 'conversation',
    'privacy', 'usage', 'personalTasks', 'personalTask', 'personalTasksIncomplete',
    'personalTasksReport', 'personalTasksDeadlines', 'personalPlans', 'personalPlan',
    'personalEvents', 'personalScheduleSummary', 'personalReminders', 'personalMemories',
    'adminDashboard', 'adminUsers', 'adminRobots', 'adminPairingRequests', 'adminAi',
    'adminProviders', 'adminModels', 'adminKeys', 'adminQuotas', 'adminFirmware',
    'adminLogs', 'adminAuditLogs', 'adminSystemLogs', 'adminResourceMetrics', 'adminSettings',
]);

const inFlightReads = new Map<string, Promise<unknown>>();
const shortReadCache = new Map<string, { data: unknown; expiresAt: number }>();
const SHORT_READ_CACHE_TTL_MS = 2000;

export function clearClientCache() {
    inFlightReads.clear();
    shortReadCache.clear();
}

// A full document navigation intentionally discards all user-scoped client state after session expiry.
/* eslint-disable @next/next/no-location-assign-relative-destination */
export async function request<T = unknown>(path: string, body?: unknown): Promise<T> {
    if (path.includes('/auth/logout') || path.includes('/auth/login')) {
        clearClientCache();
    }
    let r: Response;
    try {
        r = await fetch(path, {
            method: body === undefined ? 'GET' : 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    }
    catch {
        throw new ApiError('Mất kết nối mạng. Vui lòng kiểm tra kết nối trước khi thử lại.', 0);
    }
    const retryAfter = r.headers.get('retry-after') ?? undefined;
    let data: Record<string, unknown> = {};
    try {
        data = await r.json();
    }
    catch {
        data = {};
    }
    if (!r.ok) {
        if (r.status === 401 && typeof window !== 'undefined' && window.location.pathname !== '/login' && !path.includes('/auth/login')) {
            clearClientCache();
            try {
                if (!sessionStorage.getItem('aiva_logout_warning'))
                    sessionStorage.setItem('aiva_logout_warning', 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
            }
            catch {
                // Ignore storage errors in restricted contexts.
            }
            window.location.assign('/login');
        }
        if (r.status === 429) {
            const waitSec = retryAfter || (typeof data.retryAfter === 'string' ? data.retryAfter : undefined);
            const waitHint = waitSec ? ` Vui lòng thử lại sau ${waitSec} giây.` : ' Vui lòng chờ vài giây rồi thử lại.';
            const msg = typeof data.message === 'string' && data.message.includes('quá nhiều yêu cầu')
                ? data.message
                : `Hệ thống đang nhận quá nhiều yêu cầu cùng lúc.${waitHint}`;
            throw new ApiError(msg, 429, 'RATE_LIMITED', waitSec);
        }
        const message = typeof data.message === 'string' ? data.message : 'Yêu cầu không thành công.';
        throw new ApiError(message, r.status, typeof data.code === 'string' ? data.code : undefined, retryAfter);
    }
    return data as T;
}

export const api = <T = unknown>(operation: string, options: {
    params?: Record<string, unknown>;
    body?: Record<string, unknown>;
    query?: Record<string, string>;
    idempotencyKey?: string;
    bypassCache?: boolean;
} = {}): Promise<T> => {
    const { bypassCache, ...payloadOptions } = options;
    const isRead = READ_OPERATIONS.has(operation) && !payloadOptions.body;
    if (!isRead) {
        shortReadCache.clear();
        return request<T>('/api/backend', { operation, ...payloadOptions });
    }
    const cacheKey = JSON.stringify({ operation, params: payloadOptions.params ?? {}, query: payloadOptions.query ?? {} });
    if (!bypassCache) {
        const cached = shortReadCache.get(cacheKey);
        if (cached && cached.expiresAt > Date.now()) {
            return Promise.resolve(cached.data as T);
        }
    }
    const pending = inFlightReads.get(cacheKey);
    if (pending) {
        return pending as Promise<T>;
    }
    const promise = request<T>('/api/backend', { operation, ...payloadOptions })
        .then((res) => {
            shortReadCache.set(cacheKey, { data: res, expiresAt: Date.now() + SHORT_READ_CACHE_TTL_MS });
            return res;
        })
        .finally(() => {
            inFlightReads.delete(cacheKey);
        });
    inFlightReads.set(cacheKey, promise);
    return promise;
};
export const me = () => request<Identity>('/api/auth/me');
