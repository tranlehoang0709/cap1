import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class SystemSettingsRepository {
    private p;
    constructor(p: Pool);
    list(): Promise<RowDataPacket[]>;
    get(k: string): Promise<RowDataPacket>;
    upsert(k: string, v: unknown, u: string): Promise<RowDataPacket>;
}
