import { Pool, PoolConnection } from 'mysql2/promise';
import { AITransaction } from '../ai-providers/ai-providers.repository';
import { AdmissionInput, QuotaPolicy, QuotaTotals, UsageRow, UsageTotals } from './quotas.types';
export declare class QuotasRepository {
    private readonly pool;
    constructor(pool: Pool);
    assertSchema(): Promise<void>;
    transaction<T>(work: (tx: QuotaTransaction) => Promise<T>): Promise<T>;
    overdueRequestIds(): Promise<string[]>;
    locateRequest(id: string): Promise<UsageRow | null>;
}
export declare class QuotaTransaction {
    private readonly c;
    readonly ai: AITransaction;
    constructor(pool: Pool, c: PoolConnection);
    private rows;
    now(): Promise<Date>;
    policies(userId: string, providerId: string): Promise<QuotaPolicy[]>;
    request(id: string): Promise<UsageRow>;
    userMinuteRequests(userId: string, now: Date): Promise<string>;
    totals(userId: string, providerId: string, now: Date): Promise<QuotaTotals>;
    context(i: AdmissionInput): Promise<string | null>;
    admit(i: AdmissionInput, hash: string, policyId: string, credentialId: string | null, conversationId: string | null, now: Date, due: Date): Promise<void>;
    finalize(row: UsageRow, u: {
        status: string;
        inputTokens: number;
        outputTokens: number;
        durationMs: number;
    }, hash: string, now: Date): Promise<void>;
    markMissing(row: UsageRow): Promise<void>;
    audit(actor: string | null, action: string, entityId: string | null, metadata: unknown): Promise<void>;
    replacePolicy(userId: string, providerId: string, p: {
        requestsPerMinute: number | null;
        requestsPerDay: number | null;
        tokensPerMonth: string | null;
    }, now: Date): Promise<string>;
    statistics(userId: string | null, providerId: string | null, from: Date, to: Date): Promise<UsageTotals>;
}
