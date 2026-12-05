import { CanActivate, ExecutionContext } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { UsersService } from '../users/users.service';
import { RoleCode } from '../users/users.types';
export interface CurrentUser {
    userId: string;
    role: RoleCode;
}
export interface AuthenticatedRequest {
    headers: {
        authorization?: string;
    };
    currentUser: CurrentUser;
}
export declare abstract class AccessRoleGuard implements CanActivate {
    private readonly config;
    private readonly users;
    private readonly requiredRole?;
    constructor(config: ConfigService, users: UsersService, requiredRole?: RoleCode | undefined);
    canActivate(context: ExecutionContext): Promise<boolean>;
}
