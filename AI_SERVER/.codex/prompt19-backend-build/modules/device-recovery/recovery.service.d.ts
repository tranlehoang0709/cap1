import { ConfigService } from '@nestjs/config';
import { CurrentUser } from '../auth/access-role.guard';
import { RecoveryStore } from './recovery-store';
import { RecoveryRepository } from './recovery.repository';
export declare class RecoveryService {
    private readonly repository;
    private readonly store;
    private readonly config;
    constructor(repository: RecoveryRepository, store: RecoveryStore, config: ConfigService);
    private actor;
    private authorize;
    private device;
    private resetContract;
    private jobResult;
    private revokeResult;
    revokeDeviceAssignment(actor: CurrentUser, input: unknown, body: unknown, idempotencyKey: unknown): Promise<{
        operationId: string;
        deviceId: string;
        status: string;
        resetStatus: string;
        backupExpiresAt: Date;
    }>;
    getRecovery(actor: CurrentUser, input: unknown): Promise<{
        backups: {
            backupId: string;
            operationId: string;
            deviceId: string;
            createdAt: Date;
            expiresAt: Date;
            deletedAt: Date | null;
            restoredAt: Date | null;
        }[];
    }>;
    getResetStatus(actor: CurrentUser, input: unknown): Promise<{
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
    }>;
    requestDeviceReset(body: unknown): Promise<{
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
        claimed: boolean;
        operationId?: undefined;
        attempt?: undefined;
        challenge?: undefined;
        actions?: undefined;
    } | {
        retryAfterSeconds: number;
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
        claimed: boolean;
        operationId?: undefined;
        attempt?: undefined;
        challenge?: undefined;
        actions?: undefined;
    } | {
        claimed: boolean;
        jobId: string;
        deviceId: string;
        operationId: string;
        status: string;
        attempt: number;
        challenge: string;
        actions: string[];
    }>;
    processResetAcknowledgment(input: unknown, body: unknown): Promise<{
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
    }>;
    private validateContent;
    restoreDeviceAssignment(actor: CurrentUser, input: unknown): Promise<{
        deviceId: string;
        status: string;
        ownerUserId: string;
    }>;
    cleanupExpiredBackups(): Promise<{
        deletedCount: number;
        orphanCount: number;
    }>;
    private errors;
}
