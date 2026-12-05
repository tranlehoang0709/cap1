import { AuthenticatedUser } from '../auth/auth.types';
import { UsersService } from './users.service';
import { ListUsersQueryDto } from './dto/list-users-query.dto';
import { UpdateProfileDto } from './dto/update-profile.dto';
import { UpdatePrivacyDto } from './dto/update-privacy.dto';
import { UpdateRoleDto } from './dto/update-role.dto';
import { UpdateStatusDto } from './dto/update-status.dto';
export declare class UsersController {
    private readonly users;
    constructor(users: UsersService);
    me(user: AuthenticatedUser): Promise<import("./users.types").PublicUser>;
    updateMe(user: AuthenticatedUser, dto: UpdateProfileDto): Promise<import("./users.types").PublicUser>;
    getPrivacy(user: AuthenticatedUser): Promise<{
        save_history: boolean;
    }>;
    updatePrivacy(user: AuthenticatedUser, dto: UpdatePrivacyDto): Promise<{
        save_history: boolean;
    }>;
    list(query: ListUsersQueryDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
        items: Array<import("./users.types").PublicUser & {
            role: import("./users.types").RoleCode;
        }>;
        total: number;
    }>;
    get(id: string): Promise<{
        role: import("./users.types").RoleCode;
        id: string;
        email: string;
        display_name: string;
        status: import("./users.types").AccountStatus;
        email_verified_at: Date | null;
        last_login_at: Date | null;
        created_at: Date;
        updated_at: Date;
    }>;
    changeRole(actor: AuthenticatedUser, id: string, dto: UpdateRoleDto): Promise<import("./users.types").ChangeRoleResult>;
    changeStatus(actor: AuthenticatedUser, id: string, dto: UpdateStatusDto): Promise<import("./users.types").ChangeStatusResult>;
    disable(actor: AuthenticatedUser, id: string): Promise<import("./users.types").ChangeStatusResult>;
}
