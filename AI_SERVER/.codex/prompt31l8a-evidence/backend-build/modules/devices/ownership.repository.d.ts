import { Pool, PoolConnection } from 'mysql2/promise';
import { PairingTransaction } from '../pairing/pairing.repository';
import { HeartbeatEvent } from '../monitoring/dto/heartbeat.dto';
import { MemoryUpdateConfirmationBinding } from './memory-update-confirmation';
export interface OwnedDevice {
    id: string;
    deviceUid: string;
    displayName: string | null;
    connectionStatus: string;
}
export declare class OwnershipRepository {
    private readonly pool;
    constructor(pool: Pool);
    getUserDevices(userId: string): Promise<OwnedDevice[]>;
    canAccessDashboard(userId: string): Promise<boolean>;
    readVoicePersonalMemory(userId: string, expectedValues?: Array<[string, string]>): Promise<{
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
    withTransaction<T>(work: (tx: OwnershipTransaction) => Promise<T>): Promise<T>;
}
export declare class OwnershipTransaction {
    private readonly connection;
    updateSelectiveMemory(binding: MemoryUpdateConfirmationBinding): Promise<{
        updated: true;
        memory_id: string;
        memory_type: string;
        content: string;
    }>;
    deleteSelectiveMemory(binding: MemoryUpdateConfirmationBinding): Promise<{
        deleted: true;
        memory_id: string;
    }>;
    confirmReminderReceipt(userId: string, deviceId: string, reminderId: string, deliveryId: string): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
    voicePersonalMemory(userId: string, values: Array<[string, string]>, habitMetadata?: Record<string, Record<string, string | null>>): Promise<{
        insertedCount: number;
        updatedCount: number;
    }>;
    readonly devices: PairingTransaction;
    constructor(pool: Pool, connection: PoolConnection);
    findDeviceIdByUid(uid: string): Promise<string | null>;
    verifyDeviceOwnership(userId: string, deviceId: string): Promise<OwnedDevice | null>;
    renameUserDevice(deviceId: string, userId: string, name: string): Promise<void>;
    activeHistoryId(userId: string, deviceId: string): Promise<string | null>;
    validateDeviceCredential(deviceId: string, hash: string): Promise<boolean>;
    now(): Promise<Date>;
    presence(deviceId: string): Promise<Date | null>;
    recordHeartbeat(deviceId: string, observedAt: Date, telemetry: HeartbeatEvent['telemetry']): Promise<void>;
}
