import { FirmwareOtaRepository } from './firmware-ota.repository';
export declare class FirmwareOtaService {
    private r;
    constructor(r: FirmwareOtaRepository);
    list(): Promise<import("mysql2").RowDataPacket[]>;
    create(a: any, u: string): Promise<string>;
    release(id: string): Promise<import("mysql2").RowDataPacket>;
    check(model: string, current: string): Promise<{
        update_available: boolean;
        current_version: string;
        firmware: import("mysql2").RowDataPacket;
    }>;
    updateStatus(id: string, status: string, deviceId: string): Promise<{
        success: boolean;
    }>;
}
