import { InternalApiRepository } from './internal-api.repository';
export declare class InternalApiService {
    private readonly repo;
    constructor(repo: InternalApiRepository);
    createSession(d: Record<string, unknown>): Promise<import("mysql2").RowDataPacket>;
    updateSession(id: string, d: Record<string, unknown>): Promise<import("mysql2").RowDataPacket>;
    usage(d: Record<string, unknown>): Promise<{
        id: string;
    }>;
}
