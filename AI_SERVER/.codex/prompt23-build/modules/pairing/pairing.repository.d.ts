import { Pool, PoolConnection } from 'mysql2/promise';
import { UsersRepository } from '../users/users.repository';
import { PairingListDto } from './dto/pairing.dto';
import { ActiveAssignment, PairingCode, PairingDevice, PairingRequest } from './pairing.types';
export declare class PairingRepository {
    private readonly pool;
    constructor(pool: Pool);
    withTransaction<T>(work: (tx: PairingTransaction) => Promise<T>): Promise<T>;
    list(query: PairingListDto, userId?: string): Promise<{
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
export declare class PairingTransaction {
    private readonly connection;
    readonly users: UsersRepository;
    constructor(pool: Pool, connection: PoolConnection);
    private rows;
    findCodeByHash(hash: string): Promise<PairingCode | null>;
    lockCode(id: string): Promise<PairingCode | null>;
    findRequest(id: string, lock?: boolean): Promise<PairingRequest | null>;
    findDeviceById(id: string): Promise<PairingDevice | null>;
    getActiveAssignment(id: string): Promise<ActiveAssignment | null>;
    hasPendingRequest(deviceId: string, userId: string): Promise<boolean>;
    resetAllowsPairing(deviceId: string, codeCreatedAt: Date): Promise<boolean>;
    createRequest(deviceId: string, userId: string, codeId: string): Promise<string>;
    setLifecycle(deviceId: string, status: 'available' | 'pending_approval' | 'assigned'): Promise<void>;
    createAssignment(request: PairingRequest, adminId: string): Promise<void>;
    reviewRequest(id: string, status: 'approved' | 'rejected', adminId: string, note: string | null): Promise<void>;
    consumeCode(id: string): Promise<void>;
    reserveCodeForApproval(codeId: string, requestId: string): Promise<void>;
    writePairingAudit(adminId: string, request: PairingRequest, status: 'approved' | 'rejected', note: string | null): Promise<void>;
    writePairingRequestAudit(userId: string, requestId: string, deviceId: string): Promise<void>;
    hasAnyPending(deviceId: string): Promise<boolean>;
}
