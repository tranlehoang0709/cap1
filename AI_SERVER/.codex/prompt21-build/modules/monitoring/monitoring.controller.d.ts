import { MonitoringService } from './monitoring.service';
declare class HeartbeatDto {
    instance_code: string;
    status?: string;
    started_at?: string;
}
declare class MetricsDto {
    cpu_percent?: number;
    memory_percent?: number;
    gpu_percent?: number;
    gpu_memory_percent?: number;
    active_sessions?: number;
    recorded_at?: string;
}
export declare class MonitoringController {
    private readonly service;
    constructor(service: MonitoringService);
    dashboard(): Promise<{
        users: number;
        devices: number;
        assigned_devices: number;
        online_devices: number;
        conversations: number;
        usage_today: number;
        generated_at: string;
    }>;
    instances(): Promise<import("mysql2").RowDataPacket[]>;
    instanceMetrics(id: string, limit?: string): Promise<{
        id: string;
        instance_id: string;
        cpu_percent: number | null;
        memory_percent: number | null;
        gpu_percent: number | null;
        gpu_memory_percent: number | null;
        active_sessions: number | null;
        recorded_at: any;
    }[]>;
    heartbeat(dto: HeartbeatDto): Promise<import("mysql2").RowDataPacket>;
    metrics(id: string, dto: MetricsDto): Promise<{
        id: string;
    }>;
}
export {};
