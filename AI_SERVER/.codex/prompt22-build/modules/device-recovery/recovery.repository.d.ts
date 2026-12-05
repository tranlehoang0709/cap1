import { Pool, PoolConnection } from 'mysql2/promise';
import { OwnershipTransaction } from '../devices/ownership.repository';
import { BackupContent, StoredBackup } from './recovery-store';
export interface Assignment {
    deviceId: string;
    userId: string;
    pairingRequestId: string;
    assignedBy: string;
    assignedAt: Date;
}
export interface Operation {
    id: string;
    deviceId: string;
    formerUserId: string;
    historyId: string;
    status: string;
    revokedAt: Date | null;
    completedAt: Date | null;
}
export interface Backup extends StoredBackup {
    id: string;
    operationId: string;
    deviceId: string;
    formerUserId: string;
    createdAt: Date;
    expiresAt: Date;
    deletedAt: Date | null;
    restoredAt: Date | null;
}
export interface ResetJob {
    id: string;
    deviceId: string;
    operationId: string;
    status: string;
    attempt: number;
    sentAt: Date | null;
    acknowledgedAt: Date | null;
    lastError: string | null;
}
export declare class RecoveryRepository {
    private readonly pool;
    constructor(pool: Pool);
    transaction<T>(work: (tx: RecoveryTransaction) => Promise<T>): Promise<T>;
    expiredIds(): Promise<string[]>;
    referenced(uri: string): Promise<boolean>;
}
export declare class RecoveryTransaction {
    private readonly c;
    readonly ownership: OwnershipTransaction;
    constructor(pool: Pool, c: PoolConnection);
    private rows;
    private insertedId;
    now(): Promise<Date>;
    assignment(deviceId: string): Promise<Assignment | null>;
    assignmentApproved(a: Assignment): Promise<boolean>;
    displayName(deviceId: string): Promise<string | null>;
    history(a: Assignment): Promise<string>;
    createOperation(deviceId: string, userId: string, historyId: string, adminId: string, now: Date): Promise<string>;
    insertBackup(operationId: string, stored: StoredBackup, now: Date): Promise<string>;
    revoke(a: Assignment, historyId: string, operationId: string, adminId: string, reason: string | null, now: Date): Promise<string>;
    latestOperation(deviceId: string): Promise<Operation | null>;
    operation(id: string): Promise<Operation | null>;
    latestJob(deviceId: string): Promise<ResetJob | null>;
    job(id: string): Promise<ResetJob | null>;
    backup(id: string, lock?: boolean): Promise<Backup | null>;
    backups(deviceId: string): Promise<Backup[]>;
    backupForOperation(operationId: string): Promise<Backup | null>;
    setting(key: string): Promise<unknown>;
    saveSetting(key: string, value: unknown, actorId: string | null): Promise<void>;
    claim(job: ResetJob, challengeHash: string, now: Date): Promise<void>;
    acknowledge(job: ResetJob, success: boolean, failureCode: string | null, now: Date): Promise<void>;
    restore(backup: Backup, content: BackupContent, adminId: string, now: Date): Promise<void>;
    markDeleted(backupId: string, now: Date): Promise<void>;
    audit(actorId: string | null, action: string, entityId: string, metadata: Record<string, string | number | boolean | null>): Promise<void>;
}
