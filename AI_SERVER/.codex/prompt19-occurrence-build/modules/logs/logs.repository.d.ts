import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class LogsRepository {
    private readonly pool;
    constructor(pool: Pool);
    ingest(d: Record<string, unknown>): Promise<{
        id: string;
    }>;
    system(page: number, limit: number, severity?: string, component?: string): Promise<{
        items: RowDataPacket[];
        total: number;
    }>;
    audit(page: number, limit: number): Promise<{
        items: RowDataPacket[];
        total: number;
    }>;
}
