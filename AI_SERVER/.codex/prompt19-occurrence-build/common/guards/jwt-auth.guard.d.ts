import { CanActivate, ExecutionContext } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Reflector } from '@nestjs/core';
import { JwtService } from '@nestjs/jwt';
import { UsersService } from '../../modules/users/users.service';
export declare class JwtAuthGuard implements CanActivate {
    private readonly reflector;
    private readonly jwt;
    private readonly config;
    private readonly users;
    constructor(reflector: Reflector, jwt: JwtService, config: ConfigService, users: UsersService);
    canActivate(context: ExecutionContext): Promise<boolean>;
}
