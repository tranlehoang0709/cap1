export interface HeartbeatEvent {
    deviceUid: string;
    credential: string;
    observedAt: Date;
    telemetry?: {
        wifiRssi: number | null;
        freeHeapBytes: string | null;
        batteryPercent: number | null;
        payload: Record<string, unknown> | null;
    };
}
export declare function heartbeatInput(body: unknown): HeartbeatEvent;
