import { AdmissionInput, QuotaMode, QuotaPolicy } from '../quotas.types';
export declare function quotaId(value: unknown): string;
export declare function requestId(value: unknown): string;
export declare function tokenCount(value: unknown): string;
export declare function policyMode(p: Pick<QuotaPolicy, 'requestsPerMinute' | 'requestsPerDay' | 'tokensPerMonth'>): QuotaMode;
export declare function policyInput(body: unknown): {
    requestsPerMinute: number | null;
    requestsPerDay: number | null;
    tokensPerMonth: string | null;
    mode: QuotaMode;
    expectedPolicyId: string | null;
};
export declare function admissionInput(body: unknown): AdmissionInput;
export declare function reportInput(body: unknown): {
    requestId: string;
    providerId: string;
    status: string;
    inputTokens: number;
    outputTokens: number;
    durationMs: number;
};
export declare function statisticsInput(query: Record<string, unknown>, admin: boolean): {
    userId: string | null;
    providerId: string | null;
    from: Date | null;
    to: Date | null;
};
