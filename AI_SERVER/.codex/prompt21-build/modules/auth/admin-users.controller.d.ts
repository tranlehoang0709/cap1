import { AuthenticatedUser } from './auth.types';
import { AuthService } from './auth.service';
import { RegisterDto } from './dto/register.dto';
export declare class AdminUsersController {
    private readonly auth;
    constructor(auth: AuthService);
    create(actor: AuthenticatedUser, dto: RegisterDto): Promise<{
        id: string;
        email: string;
        display_name: string;
        verification_sent: boolean;
    }>;
}
