import { AuthenticatedRequest } from '../auth/access-role.guard';
import { PairingService } from './pairing.service';
export declare class UserPairingController {
    private readonly pairing;
    constructor(pairing: PairingService);
    create(request: AuthenticatedRequest, body: unknown): Promise<{
        id: string;
        deviceId: string;
        status: "PENDING";
    }>;
    list(request: AuthenticatedRequest, query: Record<string, unknown>): Promise<{
        items: {
            id: string;
            deviceId: string;
            userId: string;
            status: string;
            reviewNote: string | null;
            reviewedBy: string | null;
            reviewedAt: Date | null;
            createdAt: Date;
        }[];
        pagination: {
            page: number;
            limit: number;
            total: number;
        };
    }>;
}
export declare class AdminPairingController {
    private readonly pairing;
    constructor(pairing: PairingService);
    list(request: AuthenticatedRequest, query: Record<string, unknown>): Promise<{
        items: {
            id: string;
            deviceId: string;
            userId: string;
            status: string;
            reviewNote: string | null;
            reviewedBy: string | null;
            reviewedAt: Date | null;
            createdAt: Date;
        }[];
        pagination: {
            page: number;
            limit: number;
            total: number;
        };
    }>;
    approve(request: AuthenticatedRequest, id: string, body: unknown): Promise<{
        status: "APPROVED";
        assignment: {
            deviceId: string;
            userId: string;
        };
    }>;
    reject(request: AuthenticatedRequest, id: string, body: unknown): Promise<{
        status: "REJECTED";
        reviewNote: string | null;
    }>;
}
