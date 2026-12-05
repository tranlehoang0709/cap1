import { ConfigService } from '@nestjs/config';
import { AuthenticatedUser } from './auth.types';
import { DeviceToolDelegationDto } from './dto/device-tool-delegation.dto';
import { AuthService } from './auth.service';
import { RegisterDto } from './dto/register.dto';
import { LoginDto } from './dto/login.dto';
import { RefreshDto } from './dto/refresh.dto';
import { ChangePasswordDto } from './dto/change-password.dto';
import { VerifyEmailDto } from './dto/verify-email.dto';
import { ForgotPasswordDto } from './dto/forgot-password.dto';
import { ResetPasswordDto } from './dto/reset-password.dto';
import { ResendVerificationDto } from './dto/resend-verification.dto';
import { ToolDelegationDto } from './dto/tool-delegation.dto';
export declare class AuthController {
    private readonly auth;
    private readonly config;
    constructor(auth: AuthService, config: ConfigService);
    register(dto: RegisterDto): Promise<{
        id: string;
        email: string;
        display_name: string;
        verification_sent: boolean;
    }>;
    verifyEmail(dto: VerifyEmailDto): Promise<{
        success: true;
        already_verified?: boolean;
    }>;
    resendVerification(dto: ResendVerificationDto): Promise<{
        success: true;
        message: string;
    }>;
    forgotPassword(dto: ForgotPasswordDto): Promise<{
        success: true;
        message: string;
    }>;
    resetPassword(dto: ResetPasswordDto): Promise<{
        success: true;
    }>;
    login(dto: LoginDto): Promise<import("./auth.types").TokenPair>;
    refresh(dto: RefreshDto): Promise<import("./auth.types").TokenPair>;
    logout(user: AuthenticatedUser, dto: RefreshDto): Promise<{
        success: true;
    }>;
    me(user: AuthenticatedUser): AuthenticatedUser;
    issueToolDelegation(user: AuthenticatedUser, dto: ToolDelegationDto): Promise<{
        device_id?: string | undefined;
        delegation_token: string;
        token_type: "Bearer";
        expires_in: number;
        scope: "schedule.query" | "event.query" | "event.check_conflict" | "event.create" | "event.update" | "event.delete" | "planning.commit" | "task.query" | "task.create" | "task.update" | "reminder.query" | "reminder.create" | "reminder.update" | "reminder.delete" | "reminder.delivery";
        session_id: string;
    }>;
    issueDeviceToolDelegation(serviceToken: string | undefined, authorization: string | undefined, dto: DeviceToolDelegationDto): Promise<{
        device_id?: string | undefined;
        delegation_token: string;
        token_type: "Bearer";
        expires_in: number;
        scope: "schedule.query" | "event.query" | "event.check_conflict" | "event.create" | "event.update" | "event.delete" | "planning.commit" | "task.query" | "task.create" | "task.update" | "reminder.query" | "reminder.create" | "reminder.update" | "reminder.delete" | "reminder.delivery";
        session_id: string;
    }>;
    changePassword(user: AuthenticatedUser, dto: ChangePasswordDto): Promise<{
        success: true;
    }>;
}
