export declare const REQUEST_STATUSES: readonly ["pending", "approved", "rejected", "cancelled"];
export type RequestStatus = typeof REQUEST_STATUSES[number];
export declare function pairingId(value: unknown): string;
export declare function pairingCode(value: unknown): string;
export declare class CreatePairingDto {
    static parse(body: unknown): string;
}
export declare class ReviewPairingDto {
    static parse(body: unknown): string | null;
}
export declare class PairingListDto {
    page: number;
    limit: number;
    status?: RequestStatus;
    static parse(value: Record<string, unknown>): PairingListDto;
}
