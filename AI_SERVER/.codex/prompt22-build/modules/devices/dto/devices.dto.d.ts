export declare class RegisterDeviceDto {
    device_uid: string;
    display_name?: string;
    hardware_model?: string;
}
export declare class RenameDeviceDto {
    display_name: string;
}
export declare class PairingCodeDto {
    ttl_minutes: number;
}
export declare class PairDeviceDto {
    pairing_code: string;
}
export declare class ReviewPairingDto {
    note?: string;
}
export declare class PageQueryDto {
    page: number;
    limit: number;
}
export declare class HeartbeatDto {
    battery_percent?: number;
    wifi_rssi?: number;
    free_heap_bytes?: string;
}
