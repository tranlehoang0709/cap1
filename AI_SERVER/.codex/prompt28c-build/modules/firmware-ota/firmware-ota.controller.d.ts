import { AuthenticatedUser } from '../auth/auth.types';
import { DevicePrincipal as DeviceIdentity } from '../devices/devices.types';
import { FirmwareOtaService } from './firmware-ota.service';
export declare class FirmwareOtaController {
    private s;
    constructor(s: FirmwareOtaService);
    list(): Promise<import("mysql2").RowDataPacket[]>;
    create(body: any, u: AuthenticatedUser): Promise<string>;
    release(id: string): Promise<import("mysql2").RowDataPacket>;
    check(model: string, version: string): Promise<{
        update_available: boolean;
        current_version: string;
        firmware: import("mysql2").RowDataPacket;
    }>;
    status(id: string, status: string, d: DeviceIdentity): Promise<{
        success: boolean;
    }>;
}
