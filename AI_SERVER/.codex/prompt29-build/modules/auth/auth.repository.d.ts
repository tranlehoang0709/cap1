import { Pool } from 'mysql2/promise';
import { PublicUser, UserWithCredential } from '../users/users.types';
export declare class AuthRepository {
    private readonly pool;
    constructor(pool: Pool);
    findCredentialsByEmail(email: string): Promise<UserWithCredential | null>;
    findCredentialsById(userId: string): Promise<UserWithCredential | null>;
    changePassword(userId: string, passwordHash: string): Promise<void>;
    resetPassword(userId: string, passwordHash: string): Promise<void>;
    createUser(email: string, name: string, passwordHash: string, actorId?: string | null): Promise<PublicUser>;
    updateLastLogin(userId: string): Promise<void>;
    verifyEmail(userId: string): Promise<boolean>;
    createRefreshSession(userId: string, tokenHash: string, expiresAt: Date): Promise<void>;
    rotateRefreshSession(oldHash: string, newHash: string, expiresAt: Date): Promise<boolean>;
    revokeRefreshSession(tokenHash: string): Promise<void>;
    revokeAllSessions(userId: string): Promise<void>;
    countRecentEmailOtps(userId: string, purpose: OtpPurpose, since: Date): Promise<{
        count: number;
        latestCreatedAt: Date | null;
    }>;
    createEmailOtp(userId: string, purpose: OtpPurpose, codeHash: string, expiresAt: Date, maxAttempts?: number): Promise<void>;
    findLatestPendingEmailOtp(userId: string, purpose: OtpPurpose): Promise<EmailOtpRecord | null>;
    incrementEmailOtpAttempt(otpId: string): Promise<{
        attempts: number;
        max_attempts: number;
    }>;
    consumeEmailOtp(otpId: string): Promise<boolean>;
    emailOtpOutcome(userId: string, purpose: OtpPurpose, otpId?: string): Promise<string>;
    invalidatePendingEmailOtps(userId: string, purpose: OtpPurpose): Promise<void>;
    private publicUser;
}
export type OtpPurpose = 'email_verification' | 'password_reset';
export interface EmailOtpRecord {
    id: string;
    user_id: string;
    purpose: OtpPurpose;
    code_hash: string;
    attempts: number;
    max_attempts: number;
    expires_at: Date;
    consumed_at: Date | null;
    invalidated_at: Date | null;
    created_at: Date;
}
