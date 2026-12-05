import { Pool, PoolConnection } from 'mysql2/promise';
import { DeviceRecord, PairingRequestRecord } from './devices.types';
export declare class DevicesRepository {
    private readonly pool;
    private readonly connection?;
    constructor(pool: Pool, connection?: PoolConnection | undefined);
    private get db();
    transaction<T>(work: (repository: DevicesRepository) => Promise<T>): Promise<T>;
    createDevice(uid: string, name: string | null, model: string | null): Promise<DeviceRecord>;
    findById(id: string, forUpdate?: boolean): Promise<DeviceRecord | null>;
    findOwnedByUser(id: string, userId: string, forUpdate?: boolean): Promise<DeviceRecord | null>;
    findActiveOwner(deviceId: string): Promise<string | null>;
    listDevices(userId: string | null, page: number, limit: number): Promise<{
        items: DeviceRecord[];
        total: number;
    }>;
    updateName(id: string, name: string): Promise<DeviceRecord>;
    createPairingCode(deviceId: string, hash: string, expiresAt: Date): Promise<void>;
    findRequestById(id: string, forUpdate?: boolean): Promise<PairingRequestRecord | null>;
    listRequests(userId: string | null, page: number, limit: number): Promise<{
        items: PairingRequestRecord[];
        total: number;
    }>;
    private transactionConnection;
    assertPairingReady(deviceId: string): Promise<void>;
    assertCredentialReady(deviceId: string): Promise<void>;
    issueCredential(deviceId: string, hash: string): Promise<void>;
    findCredential(hash: string): Promise<{
        device_id: string;
        device_uid: string;
    } | null>;
    recordHeartbeat(deviceId: string, battery: number | null, rssi: number | null, heap: string | null): Promise<DeviceRecord>;
    audit(actorId: string | null, action: string, entityId: string, metadata: Record<string, unknown>): Promise<void>;
}
