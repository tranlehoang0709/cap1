import { LogsRepository } from './logs.repository';
export declare class LogsService {
    private readonly repo;
    constructor(repo: LogsRepository);
    ingest(data: Record<string, unknown>): Promise<{
        id: string;
    }>;
    system(page: number, limit: number, severity?: string, component?: string): Promise<{
        items: import("mysql2").RowDataPacket[];
        total: number;
    }>;
    audit(page: number, limit: number): Promise<{
        items: import("mysql2").RowDataPacket[];
        total: number;
    }>;
}
