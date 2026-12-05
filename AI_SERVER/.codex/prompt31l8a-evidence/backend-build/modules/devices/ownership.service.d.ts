import { ConfigService } from '@nestjs/config';
import { CurrentUser } from '../auth/access-role.guard';
import { OwnershipRepository, OwnershipTransaction } from './ownership.repository';
import { MemoryUpdateConfirmationVerifier } from './memory-update-confirmation';
export declare class OwnershipService {
    private readonly repository;
    private readonly config;
    private readonly memoryUpdateVerifier?;
    private readonly logger;
    constructor(repository: OwnershipRepository, config: ConfigService, memoryUpdateVerifier?: MemoryUpdateConfirmationVerifier | undefined);
    private user;
    getUserDevices(actor: CurrentUser): Promise<{
        devices: import("./ownership.repository").OwnedDevice[];
        total: number;
    }>;
    canAccessDashboard(actor: CurrentUser): Promise<{
        allowed: boolean;
        reason: string | null;
    }>;
    verifyOwnershipInTransaction(tx: OwnershipTransaction, userId: string, id: string): Promise<import("./ownership.repository").OwnedDevice>;
    verifyDeviceOwnership(actor: CurrentUser, input: unknown): Promise<import("./ownership.repository").OwnedDevice>;
    renameUserDevice(actor: CurrentUser, input: unknown, body: unknown): Promise<{
        id: string;
        displayName: string;
    }>;
    authorizeDeviceConnection(body: unknown): Promise<{
        allowed: true;
        deviceId: string;
        ownerUserId: string;
    }>;
    recordDeviceHeartbeat(body: unknown): Promise<{
        accepted: false;
        deviceId: string;
        lastSeenAt: string | null;
        reason: "STALE_OR_DUPLICATE";
    } | {
        accepted: true;
        deviceId: string;
        lastSeenAt: string;
        reason?: undefined;
    }>;
    reminderReceipt(body: unknown): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
    personalMemory(body: unknown, trace?: {
        requestId?: unknown;
        sessionRef?: unknown;
    }): Promise<{
        saved: boolean;
        name: any;
        residence: any;
        items: {
            key: string;
            value: string;
            id: string;
            updated_at: string;
        }[];
        habitMetadata: {
            [k: string]: {
                period: string | null;
                time: string | null;
                frequency: string | null;
                recurrence: string | null;
            };
        };
    }>;
    selectiveMemoryUpdate(body: unknown): Promise<{
        updated: true;
        memory_id: string;
        memory_type: string;
        content: string;
    }>;
    selectiveMemoryDelete(body: unknown): Promise<{
        deleted: true;
        memory_id: string;
    }>;
    validateAuthorizedDevice(tx: OwnershipTransaction, deviceUid: string, credential: string, unknownDeviceStatus?: 401 | 404): Promise<{
        allowed: true;
        deviceId: string;
        ownerUserId: string;
    }>;
    private database;
}
