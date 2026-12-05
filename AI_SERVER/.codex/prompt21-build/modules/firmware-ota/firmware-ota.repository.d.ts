import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class FirmwareOtaRepository {
    private p;
    constructor(p: Pool);
    list(): Promise<RowDataPacket[]>;
    create(a: any, u: string): Promise<string>;
    release(id: string): Promise<RowDataPacket>;
    latest(model: string): Promise<RowDataPacket>;
    updateStatus(id: string, status: string, deviceId: string): Promise<{
        success: boolean;
    }>;
}
