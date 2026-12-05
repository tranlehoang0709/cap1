export type DevicesErrorCode = 'DEVICE_NOT_FOUND' | 'DEVICE_NOT_OWNED' | 'DEVICE_ALREADY_ASSIGNED' | 'DEVICE_NOT_AVAILABLE' | 'PAIRING_CODE_INVALID' | 'PAIRING_REQUEST_NOT_FOUND' | 'PAIRING_REQUEST_INVALID_STATE' | 'CREDENTIAL_INVALID' | 'INVALID_INPUT' | 'DATABASE_ERROR';
export declare class DevicesServiceError extends Error {
    readonly code: DevicesErrorCode;
    constructor(code: DevicesErrorCode, message: string);
}
