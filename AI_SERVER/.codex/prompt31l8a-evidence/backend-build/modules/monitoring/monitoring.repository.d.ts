import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class MonitoringRepository {
    private readonly pool;
    constructor(pool: Pool);
    sweepStaleDevices(): Promise<number>;
    dashboard(): Promise<{
        users: number;
        devices: number;
        assigned_devices: number;
        online_devices: number;
        conversations: number;
        usage_today: number;
        generated_at: string;
    }>;
    instances(): Promise<RowDataPacket[]>;
    heartbeat(d: Record<string, unknown>): Promise<RowDataPacket>;
    metrics(instanceId: string, d: Record<string, unknown>): Promise<{
        id: string;
    }>;
    instanceMetrics(instanceId: string, limit?: number): Promise<{
        id: string;
        instance_id: string;
        cpu_percent: number | null;
        memory_percent: number | null;
        gpu_percent: number | null;
        gpu_memory_percent: number | null;
        active_sessions: number | null;
        recorded_at: any;
    }[]>;
}
