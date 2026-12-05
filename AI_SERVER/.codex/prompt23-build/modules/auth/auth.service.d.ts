import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { UsersService } from '../users/users.service';
import { AuthRepository } from './auth.repository';
import { ToolDelegationPayload, TokenPair } from './auth.types';
import { SmtpMailerService } from './smtp-mailer.service';
import { DevicesService } from '../devices/devices.service';
export declare class AuthService {
    private readonly repository;
    private readonly users;
    private readonly jwt;
    private readonly config;
    private readonly mailer?;
    private readonly devices?;
    private readonly logger;
    private readonly consumedDeviceProofNonces;
    constructor(repository: AuthRepository, users: UsersService, jwt: JwtService, config: ConfigService, mailer?: SmtpMailerService | undefined, devices?: DevicesService | undefined);
    register(email: string, displayName: string, password: string, actorId?: string | null): Promise<{
        id: string;
        email: string;
        display_name: string;
        verification_sent: boolean;
    }>;
    verifyEmail(email: string, code: string): Promise<{
        success: true;
        already_verified?: boolean;
    }>;
    private verifyEmailCode;
    resendVerification(email: string): Promise<{
        success: true;
        message: string;
    }>;
    forgotPassword(email: string): Promise<{
        success: true;
        message: string;
    }>;
    resetPassword(email: string, code: string, newPassword: string): Promise<{
        success: true;
    }>;
    login(email: string, password: string): Promise<TokenPair>;
    refresh(refreshToken: string): Promise<TokenPair>;
    logout(userId: string, refreshToken: string): Promise<{
        success: true;
    }>;
    changePassword(userId: string, currentPassword: string, newPassword: string): Promise<{
        success: true;
    }>;
    issueToolDelegation(userId: string, scope: ToolDelegationPayload['scope'], sessionId: string, deviceId?: string): Promise<{
        device_id?: string | undefined;
        delegation_token: string;
        token_type: "Bearer";
        expires_in: number;
        scope: "reminder.create" | "task.create" | "task.update" | "reminder.update" | "reminder.delete" | "event.query" | "event.check_conflict" | "event.create" | "event.update" | "event.delete" | "reminder.query" | "reminder.delivery" | "task.query" | "schedule.query" | "planning.commit";
        session_id: string;
    }>;
    issueDeviceToolDelegation(input: {
        deviceUid: string;
        credential: string;
        sessionId: string;
        scope: ToolDelegationPayload['scope'];
        proofNonce: string;
        expectedOwner?: string;
    }): Promise<{
        device_id?: string | undefined;
        delegation_token: string;
        token_type: "Bearer";
        expires_in: number;
        scope: "reminder.create" | "task.create" | "task.update" | "reminder.update" | "reminder.delete" | "event.query" | "event.check_conflict" | "event.create" | "event.update" | "event.delete" | "reminder.query" | "reminder.delivery" | "task.query" | "schedule.query" | "planning.commit";
        session_id: string;
    }>;
    private issueTokens;
    private createAccessToken;
    private createRefreshToken;
    private verifyRefresh;
    private generateOtp;
    private logOtp;
    private hashOtp;
    private safeEqualHex;
    private hashToken;
    private expirationDate;
    private isDuplicate;
}
