import { AuthenticatedUser } from '../auth/auth.types';
import { SystemSettingsService } from './system-settings.service';
export declare class SystemSettingsController {
    private s;
    constructor(s: SystemSettingsService);
    list(): Promise<import("mysql2").RowDataPacket[]>;
    get(key: string): Promise<import("mysql2").RowDataPacket>;
    upsert(key: string, value: unknown, u: AuthenticatedUser): Promise<import("mysql2").RowDataPacket>;
}
