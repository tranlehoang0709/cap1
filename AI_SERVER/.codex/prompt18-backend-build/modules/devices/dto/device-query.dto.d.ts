export declare function deviceId(value: unknown): string;
export declare class DeviceQueryDto {
    page: number;
    limit: number;
    search: string;
    connectionStatus?: string;
    static parse(input: Record<string, unknown>): DeviceQueryDto;
}
