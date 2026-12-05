import { ConfigService } from '@nestjs/config';
import { AccessRoleGuard } from '../auth/access-role.guard';
import { UsersService } from '../users/users.service';
export declare class AdminDeviceGuard extends AccessRoleGuard {
    constructor(config: ConfigService, users: UsersService);
}
