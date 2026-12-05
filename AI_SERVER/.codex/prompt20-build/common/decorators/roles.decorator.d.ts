import { RoleCode } from '../../modules/users/users.types';
export declare const ROLES_KEY = "roles";
export declare const Roles: (...roles: RoleCode[]) => import("@nestjs/common").CustomDecorator<string>;
