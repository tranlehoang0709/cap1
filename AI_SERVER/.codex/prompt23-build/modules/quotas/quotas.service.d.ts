import { ConfigService } from '@nestjs/config';
import { AiProvidersService } from '../ai-providers/ai-providers.service';
import { CurrentUser } from '../auth/access-role.guard';
import { QuotasRepository } from './quotas.repository';
export declare class QuotasService {
    private readonly repo;
    private readonly providers;
    private readonly config;
    constructor(repo: QuotasRepository, providers: AiProvidersService, config: ConfigService);
    reportTimeoutSeconds(): number;
    private database;
    private user;
    private policy;
    private remaining;
    private replay;
    authorizeAIRequest(body: unknown): Promise<{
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
    recordAIUsage(body: unknown): Promise<{
        requestId: string;
        status: string;
        recorded: boolean;
        replayed: boolean;
        budgetExceeded: boolean;
    }>;
    markMissingReports(): Promise<{
        marked: number;
    }>;
    private admin;
    private policyContext;
    getQuotaPolicy(actor: CurrentUser, userId: string, providerId: string): Promise<{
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
    updateQuotaPolicy(actor: CurrentUser, userId: string, providerId: string, body: unknown): Promise<{
        userId: string;
        providerId: string;
        policyId: string;
        mode: import("./quotas.types").QuotaMode;
        requestsPerMinute: number | null;
        requestsPerDay: number | null;
        tokensPerMonth: string | null;
    }>;
    getUsageStatistics(actor: CurrentUser, query: Record<string, unknown>): Promise<{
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
