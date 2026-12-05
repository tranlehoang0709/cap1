import { UsersRepository } from './users.repository';
import { CanLoginResult, ChangeRoleResult, ChangeStatusResult, PublicUser, RoleCode, UserId } from './users.types';
export declare class UsersService {
    private readonly usersRepository;
    constructor(usersRepository: UsersRepository);
    getUserById(id: UserId): Promise<PublicUser>;
    listUsers(page: number, limit: number, search?: string): Promise<{
        items: Array<PublicUser & {
            role: RoleCode;
        }>;
        total: number;
    }>;
    updateProfile(id: UserId, displayName: string): Promise<PublicUser>;
    getPrivacy(id: UserId): Promise<{
        save_history: boolean;
    }>;
    updatePrivacy(id: UserId, saveHistory: boolean): Promise<{
        save_history: boolean;
    }>;
    getUserRole(id: UserId): Promise<RoleCode>;
    isEmailVerified(id: UserId): Promise<boolean>;
    canLogin(id: UserId): Promise<CanLoginResult>;
    assignDefaultRole(id: UserId): Promise<RoleCode>;
    changeUserRole(actorId: UserId, targetUserId: UserId, requestedRole: string): Promise<ChangeRoleResult>;
    changeAccountStatus(actorId: UserId, targetUserId: UserId, requestedStatus: string): Promise<ChangeStatusResult>;
    private lockAdminRole;
    private lockActorAndTarget;
    private assertActiveAdmin;
    private requireSingleRole;
    private isAllowedTransition;
    private normalizeUserId;
    private withDatabaseErrors;
}
