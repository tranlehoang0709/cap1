import { CanActivate, ExecutionContext } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { AccessRoleGuard } from '../auth/access-role.guard';
import { UsersService } from '../users/users.service';
export declare class AIActorGuard extends AccessRoleGuard {
    constructor(config: ConfigService, users: UsersService);
}
export declare class InternalAIConfigGuard implements CanActivate {
    private readonly config;
    constructor(config: ConfigService);
    canActivate(context: ExecutionContext): boolean;
}
