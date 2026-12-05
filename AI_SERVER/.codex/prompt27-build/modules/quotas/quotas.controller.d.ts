import { AuthenticatedRequest } from '../auth/access-role.guard';
import { QuotasService } from './quotas.service';
export declare class InternalQuotasController {
    private readonly quotas;
    constructor(quotas: QuotasService);
    admit(body: unknown): Promise<{
        allowed: false;
        requestId: string;
        providerId: string;
        replayed: true;
        executionAllowed: false;
        state: string;
        reason: string;
    } | {
        allowed: true;
        requestId: string;
        providerId: string;
        credentialId: string | null;
        mode: import("./quotas.types").QuotaMode;
        remainingQuota: {
            requestsPerMinute: string | null;
            requestsPerDay: string | null;
            tokensPerMonth: string | null;
        };
        reservedTokens: string | null;
        reportDueAt: string;
        replayed: false;
        executionAllowed: true;
    }>;
    usage(body: unknown): Promise<{
        requestId: string;
        status: string;
        recorded: boolean;
        replayed: boolean;
        budgetExceeded: boolean;
    }>;
}
export declare class AdminQuotasController {
    private readonly quotas;
    constructor(quotas: QuotasService);
    get(req: AuthenticatedRequest, userId: string, providerId: string): Promise<{
        userId: string;
        providerId: string;
        policyId: null;
        mode: null;
        policyStatus: string;
        requestsPerMinute?: undefined;
        requestsPerDay?: undefined;
        tokensPerMonth?: undefined;
    } | {
        userId: string;
        providerId: string;
        policyId: string;
        mode: import("./quotas.types").QuotaMode;
        requestsPerMinute: number | null;
        requestsPerDay: number | null;
        tokensPerMonth: string | null;
        policyStatus?: undefined;
    }>;
    put(req: AuthenticatedRequest, userId: string, providerId: string, body: unknown): Promise<{
        userId: string;
        providerId: string;
        policyId: string;
        mode: import("./quotas.types").QuotaMode;
        requestsPerMinute: number | null;
        requestsPerDay: number | null;
        tokensPerMonth: string | null;
    }>;
    usage(req: AuthenticatedRequest, query: Record<string, unknown>): Promise<{
        policyStatus: string;
        mode: string | null;
        quotaLimit: unknown;
        remainingQuota: unknown;
        range: {
            from: string;
            to: string;
        };
        quotaWindowAt: string;
        quotaUnboundedRequests: string;
        admissionBlockedByUnboundedRequests: boolean;
        requestsUsed: string;
        inputTokens: string;
        outputTokens: string;
        reservedTokens: string;
        unboundedRequests: string;
    }>;
}
export declare class UserUsageController {
    private readonly quotas;
    constructor(quotas: QuotasService);
    usage(req: AuthenticatedRequest, query: Record<string, unknown>): Promise<{
        policyStatus: string;
        mode: string | null;
        quotaLimit: unknown;
        remainingQuota: unknown;
        range: {
            from: string;
            to: string;
        };
        quotaWindowAt: string;
        quotaUnboundedRequests: string;
        admissionBlockedByUnboundedRequests: boolean;
        requestsUsed: string;
        inputTokens: string;
        outputTokens: string;
        reservedTokens: string;
        unboundedRequests: string;
    }>;
}
