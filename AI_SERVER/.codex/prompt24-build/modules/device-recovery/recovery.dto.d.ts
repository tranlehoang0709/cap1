import { deviceId } from '../devices/dto/device-query.dto';
export { deviceId as recoveryId };
export declare function revokeInput(body: unknown, header: unknown): {
    reason: string | null;
    key: string;
};
export declare function claimInput(body: unknown): string;
export declare function ackInput(body: unknown): {
    deviceId: string;
    attempt: number;
    challenge: string;
    result: "success" | "failed";
    failureCode: string | undefined;
};
