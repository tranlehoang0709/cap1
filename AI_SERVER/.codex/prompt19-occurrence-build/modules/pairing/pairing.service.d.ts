import { CurrentUser } from '../auth/access-role.guard';
import { PairingRepository, PairingTransaction } from './pairing.repository';
import { PairingCode } from './pairing.types';
export declare class PairingService {
    private readonly repository;
    constructor(repository: PairingRepository);
    private requireRole;
    private authorizeTransaction;
    validatePairingCode(tx: PairingTransaction, raw: unknown): Promise<PairingCode>;
    private checkDeviceEligibility;
    createPairingRequest(actor: CurrentUser, body: unknown): Promise<{
        id: string;
        deviceId: string;
        status: "PENDING";
    }>;
    listPairingRequests(actor: CurrentUser, input: Record<string, unknown>): Promise<{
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
    approvePairing(requestId: unknown, actor: CurrentUser, body: unknown): Promise<{
        status: "APPROVED";
        assignment: {
            deviceId: string;
            userId: string;
        };
    }>;
    rejectPairing(requestId: unknown, actor: CurrentUser, body: unknown): Promise<{
        status: "REJECTED";
        reviewNote: string | null;
    }>;
    private databaseOperation;
}
