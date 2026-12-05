import { AuthenticatedRequest } from '../auth/access-role.guard';
import { RecoveryService } from './recovery.service';
export declare class RecoveryController {
    private readonly recovery;
    constructor(recovery: RecoveryService);
    revoke(req: AuthenticatedRequest, id: string, body: unknown, key: unknown): Promise<{
        operationId: string;
        deviceId: string;
        status: string;
        resetStatus: string;
        backupExpiresAt: Date;
    }>;
    recoveryMetadata(req: AuthenticatedRequest, id: string): Promise<{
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
    status(req: AuthenticatedRequest, id: string): Promise<{
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
    }>;
    restore(req: AuthenticatedRequest, id: string): Promise<{
        deviceId: string;
        status: string;
        ownerUserId: string;
    }>;
}
export declare class InternalResetController {
    private readonly recovery;
    constructor(recovery: RecoveryService);
    claim(body: unknown): Promise<{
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
    acknowledge(id: string, body: unknown): Promise<{
        jobId: string;
        deviceId: string;
        status: string;
        acknowledgedAt: Date | null;
    }>;
}
