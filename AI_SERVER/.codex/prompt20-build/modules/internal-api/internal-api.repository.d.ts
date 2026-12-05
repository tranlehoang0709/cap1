import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class InternalApiRepository {
    private readonly pool;
    constructor(pool: Pool);
    createSession(d: Record<string, unknown>): Promise<RowDataPacket>;
    session(id: string): Promise<RowDataPacket>;
    updateSession(id: string, d: Record<string, unknown>): Promise<RowDataPacket>;
    usage(d: Record<string, unknown>): Promise<{
        id: string;
    }>;
}
