import { LogsService } from './logs.service';
declare class LogIngestDto {
    instance_id?: number;
    device_id?: number;
    severity: string;
    component: string;
    event_code?: string;
    message?: string;
    occurred_at?: string;
}
export declare class LogsController {
    private readonly service;
    constructor(service: LogsService);
    ingest(dto: LogIngestDto): Promise<{
        id: string;
    }>;
    system(page?: string, limit?: string, severity?: string, component?: string): Promise<{
        items: import("mysql2").RowDataPacket[];
        total: number;
    }>;
    audit(page?: string, limit?: string): Promise<{
        items: import("mysql2").RowDataPacket[];
        total: number;
    }>;
}
export {};
