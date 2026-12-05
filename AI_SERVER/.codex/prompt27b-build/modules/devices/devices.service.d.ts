import { DevicesRepository } from './devices.repository';
import { PairingService } from '../pairing/pairing.service';
import { DevicePrincipal, DeviceRecord, PairingRequestRecord } from './devices.types';
export declare class DevicesService {
    private readonly repository;
    private readonly pairing;
    constructor(repository: DevicesRepository, pairing: PairingService);
    register(uid: string, name?: string, model?: string, actorId?: string | null): Promise<{
        pairing_code: string;
        expires_at: Date;
        id: string;
        device_uid: string;
        display_name: string | null;
        hardware_model: string | null;
        lifecycle_status: import("./devices.types").DeviceLifecycleStatus;
        connection_status: import("./devices.types").ConnectionStatus;
        last_seen_at: Date | null;
        battery_percent: number | null;
        wifi_rssi: number | null;
        created_at: Date;
        updated_at: Date;
    }>;
    list(userId: string | null, page: number, limit: number): Promise<{
        items: DeviceRecord[];
        total: number;
    }>;
    getOwned(userId: string, deviceId: string): Promise<DeviceRecord>;
    rename(userId: string, deviceId: string, name: string): Promise<DeviceRecord>;
    createPairingCode(actorId: string, deviceId: string, ttlMinutes: number): Promise<{
        pairing_code: string;
        expires_at: Date;
    }>;
    private issuePairingCode;
    requestPairing(userId: string, code: string): Promise<PairingRequestRecord>;
    private requestRecord;
    listRequests(userId: string | null, page: number, limit: number): Promise<{
        items: PairingRequestRecord[];
        total: number;
    }>;
    reviewPairing(adminId: string, requestId: string, approved: boolean, note?: string): Promise<PairingRequestRecord>;
    unlink(_userId: string, _deviceId: string): Promise<never>;
    issueCredential(actorId: string, deviceId: string): Promise<{
        credential: string;
    }>;
    verifyCredential(credential: string): Promise<DevicePrincipal>;
    ownerForDevice(deviceId: string): Promise<string | null>;
    heartbeat(principal: DevicePrincipal, battery: number | undefined, rssi: number | undefined, heap: string | undefined): Promise<DeviceRecord>;
    private hash;
    private wrap;
    private databaseError;
    private duplicate;
}
