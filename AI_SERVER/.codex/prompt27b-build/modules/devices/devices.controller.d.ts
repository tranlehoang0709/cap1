import { AuthenticatedUser } from '../auth/auth.types';
import { DevicesService } from './devices.service';
import { HeartbeatDto, PageQueryDto, PairDeviceDto, PairingCodeDto, RegisterDeviceDto, RenameDeviceDto, ReviewPairingDto } from './dto/devices.dto';
import { DevicePrincipal as DeviceIdentity } from './devices.types';
export declare class DevicesController {
    private readonly devices;
    constructor(devices: DevicesService);
    listMine(user: AuthenticatedUser, query: PageQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./devices.types").DeviceRecord[];
        total: number;
    }>;
    getMine(user: AuthenticatedUser, id: string): Promise<import("./devices.types").DeviceRecord>;
    rename(user: AuthenticatedUser, id: string, dto: RenameDeviceDto): Promise<import("./devices.types").DeviceRecord>;
    unlink(user: AuthenticatedUser, id: string): Promise<never>;
    requestPairing(user: AuthenticatedUser, dto: PairDeviceDto): Promise<import("./devices.types").PairingRequestRecord>;
    pairingRequests(user: AuthenticatedUser, query: PageQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./devices.types").PairingRequestRecord[];
        total: number;
    }>;
    register(admin: AuthenticatedUser, dto: RegisterDeviceDto): Promise<{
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
    listAll(query: PageQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./devices.types").DeviceRecord[];
        total: number;
    }>;
    code(admin: AuthenticatedUser, id: string, dto: PairingCodeDto): Promise<{
        pairing_code: string;
        expires_at: Date;
    }>;
    credential(admin: AuthenticatedUser, id: string): Promise<{
        credential: string;
    }>;
    listPairingRequests(query: PageQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: import("./devices.types").PairingRequestRecord[];
        total: number;
    }>;
    approve(admin: AuthenticatedUser, id: string, dto: ReviewPairingDto): Promise<import("./devices.types").PairingRequestRecord>;
    reject(admin: AuthenticatedUser, id: string, dto: ReviewPairingDto): Promise<import("./devices.types").PairingRequestRecord>;
    me(device: DeviceIdentity): {
        device_id: string;
        device_uid: string;
    };
    heartbeat(device: DeviceIdentity, dto: HeartbeatDto): Promise<import("./devices.types").DeviceRecord>;
    private page;
}
