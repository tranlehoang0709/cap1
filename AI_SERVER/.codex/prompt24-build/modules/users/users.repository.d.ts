import { Pool, PoolConnection } from 'mysql2/promise';
import { AccountStatus, AuditMetadata, PublicUser, RoleCode, RoleRecord, UserId, UserWithCredential } from './users.types';
export declare class UsersRepository {
    private readonly pool;
    private readonly transactionConnection?;
    constructor(pool: Pool, transactionConnection?: PoolConnection | undefined);
    private get executor();
    private selectRows;
    findById(userId: UserId): Promise<PublicUser | null>;
    findByEmail(email: string): Promise<UserWithCredential | null>;
    listUsers(page: number, limit: number, search?: string): Promise<{
        items: Array<PublicUser & {
            role: RoleCode;
            robot_count: number;
        }>;
        total: number;
    }>;
    updateProfile(userId: UserId, displayName: string): Promise<PublicUser>;
    getSaveHistory(userId: UserId): Promise<boolean>;
    setSaveHistory(userId: UserId, saveHistory: boolean): Promise<boolean>;
    findUserRoles(userId: UserId): Promise<RoleRecord[]>;
    findRoleByCode(code: RoleCode): Promise<RoleRecord | null>;
    findByIdForUpdate(userId: UserId): Promise<PublicUser | null>;
    lockRoleByCode(code: RoleCode): Promise<RoleRecord | null>;
    replaceUserRole(userId: UserId, roleId: number): Promise<void>;
    updateStatus(userId: UserId, status: AccountStatus): Promise<Date>;
    revokeAllSessions(userId: UserId): Promise<number>;
    insertAuditLog(actorUserId: UserId | null, action: string, entityType: string, entityId: string, metadata: AuditMetadata): Promise<void>;
    countActiveAdmins(): Promise<number>;
    withTransaction<T>(work: (transaction: UsersRepository) => Promise<T>): Promise<T>;
    private toPublicUser;
    private toUserWithCredential;
}
