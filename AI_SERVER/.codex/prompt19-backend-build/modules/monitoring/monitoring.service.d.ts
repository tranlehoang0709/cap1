import { MonitoringRepository } from './monitoring.repository';
export declare class MonitoringService {
    private readonly repo;
    constructor(repo: MonitoringRepository);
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
    instanceMetrics(id: string, limit?: number): Promise<{
        id: string;
        instance_id: string;
        cpu_percent: number | null;
        memory_percent: number | null;
        gpu_percent: number | null;
        gpu_memory_percent: number | null;
        active_sessions: number | null;
        recorded_at: any;
    }[]>;
    heartbeat(data: Record<string, unknown>): Promise<import("mysql2").RowDataPacket>;
    metrics(id: string, data: Record<string, unknown>): Promise<{
        id: string;
    }>;
}
