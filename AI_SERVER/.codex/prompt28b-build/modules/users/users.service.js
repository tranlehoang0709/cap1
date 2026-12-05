"use strict";
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.UsersService = void 0;
const common_1 = require("@nestjs/common");
const users_errors_1 = require("./users.errors");
const users_repository_1 = require("./users.repository");
const ACCOUNT_STATUSES = ['active', 'suspended', 'disabled'];
const ROLE_CODES = ['ADMIN', 'USER'];
let UsersService = class UsersService {
    usersRepository;
    constructor(usersRepository) {
        this.usersRepository = usersRepository;
    }
    async getUserById(id) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(async () => {
            const user = await this.usersRepository.findById(userId);
            if (!user) {
                throw new users_errors_1.UsersServiceError('USER_NOT_FOUND', 'User was not found');
            }
            return user;
        });
    }
    async listUsers(page, limit, search) {
        return this.withDatabaseErrors(() => this.usersRepository.listUsers(page, limit, search?.trim() || undefined));
    }
    async updateProfile(id, displayName) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(async () => {
            const user = await this.usersRepository.updateProfile(userId, displayName.trim());
            await this.usersRepository.insertAuditLog(userId, 'USER_PROFILE_UPDATED', 'USER', userId, { display_name_changed: true });
            return user;
        });
    }
    async getPrivacy(id) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(async () => ({ save_history: await this.usersRepository.getSaveHistory(userId) }));
    }
    async updatePrivacy(id, saveHistory) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(async () => {
            await this.usersRepository.setSaveHistory(userId, saveHistory);
            await this.usersRepository.insertAuditLog(userId, 'USER_PRIVACY_UPDATED', 'USER', userId, { save_history: saveHistory });
            return { save_history: saveHistory };
        });
    }
    async getUserRole(id) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(async () => {
            const user = await this.usersRepository.findById(userId);
            if (!user) {
                throw new users_errors_1.UsersServiceError('USER_NOT_FOUND', 'User was not found');
            }
            const role = this.requireSingleRole(await this.usersRepository.findUserRoles(userId));
            return role.code;
        });
    }
    async isEmailVerified(id) {
        const user = await this.getUserById(id);
        return user.email_verified_at !== null;
    }
    async canLogin(id) {
        const user = await this.getUserById(id);
        if (user.status === 'suspended') {
            return { allowed: false, reason: 'ACCOUNT_SUSPENDED' };
        }
        if (user.status === 'disabled') {
            return { allowed: false, reason: 'ACCOUNT_DISABLED' };
        }
        if (user.status !== 'active') {
            return { allowed: false, reason: 'INVALID_STATUS' };
        }
        if (user.email_verified_at === null) {
            return { allowed: false, reason: 'EMAIL_NOT_VERIFIED' };
        }
        return { allowed: true, reason: null };
    }
    async assignDefaultRole(id) {
        const userId = this.normalizeUserId(id);
        return this.withDatabaseErrors(() => this.usersRepository.withTransaction(async (transaction) => {
            const user = await transaction.findByIdForUpdate(userId);
            if (!user) {
                throw new users_errors_1.UsersServiceError('USER_NOT_FOUND', 'User was not found');
            }
            const existingRoles = await transaction.findUserRoles(userId);
            if (existingRoles.length > 1) {
                throw new users_errors_1.UsersServiceError('ROLE_DATA_INCONSISTENT', 'User has more than one role');
            }
            if (existingRoles.length === 1) {
                const existingRole = this.requireSingleRole(existingRoles);
                if (existingRole.code === 'USER') {
                    return 'USER';
                }
                throw new users_errors_1.UsersServiceError('INVALID_ROLE', 'A user who already has a role cannot be assigned the default role');
            }
            const defaultRole = await transaction.findRoleByCode('USER');
            if (!defaultRole) {
                throw new users_errors_1.UsersServiceError('ROLE_NOT_FOUND', 'USER role was not found');
            }
            await transaction.replaceUserRole(userId, defaultRole.id);
            await transaction.insertAuditLog(null, 'USER_ROLE_ASSIGNED', 'USER', userId, {
                previous_role: null,
                current_role: 'USER',
            });
            return 'USER';
        }));
    }
    async changeUserRole(actorId, targetUserId, requestedRole) {
        const actor = this.normalizeUserId(actorId);
        const target = this.normalizeUserId(targetUserId);
        if (!ROLE_CODES.includes(requestedRole)) {
            throw new users_errors_1.UsersServiceError('INVALID_ROLE', 'Role must be ADMIN or USER');
        }
        const newRole = requestedRole;
        return this.withDatabaseErrors(() => this.usersRepository.withTransaction(async (transaction) => {
            await this.lockAdminRole(transaction);
            const users = await this.lockActorAndTarget(transaction, actor, target);
            this.assertActiveAdmin(users.actor, users.actorRoles);
            const targetRoles = this.requireSingleRole(await transaction.findUserRoles(target));
            const currentRole = targetRoles.code;
            if (currentRole === newRole) {
                return { user_id: target, previous_role: currentRole, current_role: currentRole };
            }
            const role = await transaction.findRoleByCode(newRole);
            if (!role) {
                throw new users_errors_1.UsersServiceError('ROLE_NOT_FOUND', `${newRole} role was not found`);
            }
            if (currentRole === 'ADMIN' && newRole === 'USER' && users.target.status === 'active') {
                if (await transaction.countActiveAdmins() <= 1) {
                    throw new users_errors_1.UsersServiceError('LAST_ADMIN_PROTECTED', 'The last active Admin cannot be demoted');
                }
            }
            await transaction.replaceUserRole(target, role.id);
            await transaction.insertAuditLog(actor, 'USER_ROLE_CHANGED', 'USER', target, {
                previous_role: currentRole,
                current_role: newRole,
            });
            return { user_id: target, previous_role: currentRole, current_role: newRole };
        }));
    }
    async changeAccountStatus(actorId, targetUserId, requestedStatus) {
        const actor = this.normalizeUserId(actorId);
        const target = this.normalizeUserId(targetUserId);
        if (!ACCOUNT_STATUSES.includes(requestedStatus)) {
            throw new users_errors_1.UsersServiceError('INVALID_STATUS', 'Status must be active, suspended, or disabled');
        }
        const newStatus = requestedStatus;
        return this.withDatabaseErrors(() => this.usersRepository.withTransaction(async (transaction) => {
            await this.lockAdminRole(transaction);
            const users = await this.lockActorAndTarget(transaction, actor, target);
            this.assertActiveAdmin(users.actor, users.actorRoles);
            const targetRole = this.requireSingleRole(await transaction.findUserRoles(target));
            const previousStatus = users.target.status;
            if (previousStatus === newStatus) {
                return {
                    user_id: target,
                    previous_status: previousStatus,
                    current_status: newStatus,
                    sessions_revoked: 0,
                    updated_at: users.target.updated_at,
                };
            }
            if (!this.isAllowedTransition(previousStatus, newStatus)) {
                throw new users_errors_1.UsersServiceError('INVALID_STATUS', `Transition ${previousStatus} -> ${newStatus} is not allowed`);
            }
            if (targetRole.code === 'ADMIN'
                && previousStatus === 'active'
                && newStatus !== 'active'
                && await transaction.countActiveAdmins() <= 1) {
                throw new users_errors_1.UsersServiceError('LAST_ADMIN_PROTECTED', 'The last active Admin cannot be suspended or disabled');
            }
            const updatedAt = await transaction.updateStatus(target, newStatus);
            const sessionsRevoked = newStatus === 'active' ? 0 : await transaction.revokeAllSessions(target);
            await transaction.insertAuditLog(actor, 'USER_STATUS_CHANGED', 'USER', target, {
                previous_status: previousStatus,
                current_status: newStatus,
                sessions_revoked: sessionsRevoked,
            });
            return {
                user_id: target,
                previous_status: previousStatus,
                current_status: newStatus,
                sessions_revoked: sessionsRevoked,
                updated_at: updatedAt,
            };
        }));
    }
    async lockAdminRole(transaction) {
        const adminRole = await transaction.lockRoleByCode('ADMIN');
        if (!adminRole) {
            throw new users_errors_1.UsersServiceError('ROLE_NOT_FOUND', 'ADMIN role was not found');
        }
        return adminRole;
    }
    async lockActorAndTarget(transaction, actorId, targetId) {
        const ids = actorId === targetId
            ? [actorId]
            : [actorId, targetId].sort((left, right) => (BigInt(left) < BigInt(right) ? -1 : 1));
        const locked = new Map();
        for (const id of ids) {
            locked.set(id, await transaction.findByIdForUpdate(id));
        }
        const actor = locked.get(actorId);
        if (!actor) {
            throw new users_errors_1.UsersServiceError('FORBIDDEN', 'Actor is not authorized to manage users');
        }
        const target = locked.get(targetId);
        if (!target) {
            throw new users_errors_1.UsersServiceError('USER_NOT_FOUND', 'User was not found');
        }
        const actorRoles = await transaction.findUserRoles(actorId);
        return { actor, target, actorRoles };
    }
    assertActiveAdmin(user, roles) {
        const role = this.requireSingleRole(roles);
        if (role.code !== 'ADMIN' || user.status !== 'active' || user.email_verified_at === null) {
            throw new users_errors_1.UsersServiceError('FORBIDDEN', 'An active, email-verified Admin account is required');
        }
    }
    requireSingleRole(roles) {
        if (roles.length !== 1 || !ROLE_CODES.includes(roles[0].code)) {
            throw new users_errors_1.UsersServiceError('ROLE_DATA_INCONSISTENT', 'User must have exactly one recognized role');
        }
        return roles[0];
    }
    isAllowedTransition(previous, next) {
        if (!ACCOUNT_STATUSES.includes(previous) || !ACCOUNT_STATUSES.includes(next)) {
            return false;
        }
        const transitions = {
            active: ['suspended', 'disabled'],
            suspended: ['active', 'disabled'],
            disabled: ['active'],
        };
        return transitions[previous].includes(next);
    }
    normalizeUserId(id) {
        if (typeof id === 'number' && (!Number.isSafeInteger(id) || id <= 0)) {
            throw new users_errors_1.UsersServiceError('INVALID_INPUT', 'User ID must be a positive safe integer or decimal string');
        }
        if (typeof id !== 'number' && !/^\d+$/.test(id)) {
            throw new users_errors_1.UsersServiceError('INVALID_INPUT', 'User ID must be a positive integer');
        }
        let normalized;
        try {
            normalized = BigInt(id);
        }
        catch {
            throw new users_errors_1.UsersServiceError('INVALID_INPUT', 'User ID must be a positive integer');
        }
        if (normalized <= 0n || normalized > 9223372036854775807n) {
            throw new users_errors_1.UsersServiceError('INVALID_INPUT', 'User ID is outside the supported BIGINT range');
        }
        return normalized.toString();
    }
    async withDatabaseErrors(operation) {
        try {
            return await operation();
        }
        catch (error) {
            if (error instanceof users_errors_1.UsersServiceError) {
                throw error;
            }
            throw new users_errors_1.UsersServiceError('DATABASE_ERROR', 'A database operation failed');
        }
    }
};
exports.UsersService = UsersService;
exports.UsersService = UsersService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [users_repository_1.UsersRepository])
], UsersService);
//# sourceMappingURL=users.service.js.map