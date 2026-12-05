import { SystemSettingsRepository } from './system-settings.repository';
export declare class SystemSettingsService {
    private r;
    constructor(r: SystemSettingsRepository);
    list(): Promise<import("mysql2").RowDataPacket[]>;
    get(k: string): Promise<import("mysql2").RowDataPacket>;
    upsert(k: string, v: unknown, u: string): Promise<import("mysql2").RowDataPacket>;
}
