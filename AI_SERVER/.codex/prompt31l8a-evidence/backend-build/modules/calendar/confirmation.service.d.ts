import { ConfigService } from '@nestjs/config';
type TaskConfirmationScope = 'plan.update' | 'plan.create.conflict' | 'deadline.configure' | 'task.create' | 'task.update' | 'task.delete' | 'reminder.create' | 'reminder.create.series' | 'reminder.update' | 'reminder.delete';
export type PendingCalendarOperation = {
    id: string;
    userId: string;
    deviceId: string;
    sessionId: string;
    operation: 'create' | 'update' | 'delete' | TaskConfirmationScope;
    payload: any;
    payloadHash: string;
    expiresAt: number;
    used: boolean;
    execution?: {
        status: 'SUCCESS' | 'FAILED' | 'UNKNOWN';
        result?: any;
    };
};
export declare class CalendarConfirmationService {
    private readonly secretProvider;
    private readonly pending;
    constructor(secretProvider: ConfigService);
    private hash;
    prepare(input: Omit<PendingCalendarOperation, 'id' | 'payloadHash' | 'expiresAt' | 'used'> & {
        ttlMs?: number;
    }): {
        pending_id: `${string}-${string}-${string}-${string}-${string}`;
        payload_hash: string;
        expires_at: string;
    };
    consumeTask(id: string, userId: string, deviceId: string, sessionId: string, scope?: TaskConfirmationScope): any;
    executeTask(id: string, userId: string, deviceId: string, sessionId: string, scope: TaskConfirmationScope, work: (payload: any) => Promise<any>, expectedAction?: string): Promise<any>;
    private bound;
    executionReceipt(id: string, userId: string, deviceId: string, sessionId: string, scope: string, readback: (result: any) => Promise<any>): Promise<{
        status: "UNKNOWN" | "SUCCESS" | "FAILED";
        execution_id?: undefined;
        data?: undefined;
    } | {
        status: "SUCCESS";
        execution_id: string;
        data: any;
    }>;
    confirm(id: string, userId: string, deviceId: string, sessionId: string, payload: any, scope?: string): {
        confirmation_proof: string;
        payload_hash: string;
    };
}
export {};
