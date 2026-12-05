"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __decorate = (this && this.__decorate) || function (decorators, target, key, desc) {
    var c = arguments.length, r = c < 3 ? target : desc === null ? desc = Object.getOwnPropertyDescriptor(target, key) : desc, d;
    if (typeof Reflect === "object" && typeof Reflect.decorate === "function") r = Reflect.decorate(decorators, target, key, desc);
    else for (var i = decorators.length - 1; i >= 0; i--) if (d = decorators[i]) r = (c < 3 ? d(r) : c > 3 ? d(target, key, r) : d(target, key)) || r;
    return c > 3 && r && Object.defineProperty(target, key, r), r;
};
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __metadata = (this && this.__metadata) || function (k, v) {
    if (typeof Reflect === "object" && typeof Reflect.metadata === "function") return Reflect.metadata(k, v);
};
var __param = (this && this.__param) || function (paramIndex, decorator) {
    return function (target, key) { decorator(target, key, paramIndex); }
};
var AuthService_1;
Object.defineProperty(exports, "__esModule", { value: true });
exports.AuthService = void 0;
const node_crypto_1 = require("node:crypto");
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const jwt_1 = require("@nestjs/jwt");
const bcrypt = __importStar(require("bcrypt"));
const users_service_1 = require("../users/users.service");
const auth_repository_1 = require("./auth.repository");
const smtp_mailer_service_1 = require("./smtp-mailer.service");
const devices_service_1 = require("../devices/devices.service");
const OTP_TTL_MS = 5 * 60 * 1000;
const OTP_MAX_ATTEMPTS = 5;
const OTP_RESEND_COOLDOWN_MS = 60 * 1000;
const OTP_RESEND_WINDOW_MS = 15 * 60 * 1000;
const OTP_MAX_PER_WINDOW = 5;
let AuthService = AuthService_1 = class AuthService {
    repository;
    users;
    jwt;
    config;
    mailer;
    devices;
    logger = new common_1.Logger(AuthService_1.name);
    consumedDeviceProofNonces = new Set();
    constructor(repository, users, jwt, config, mailer, devices) {
        this.repository = repository;
        this.users = users;
        this.jwt = jwt;
        this.config = config;
        this.mailer = mailer;
        this.devices = devices;
    }
    async register(email, displayName, password, actorId = null) {
        if (Buffer.byteLength(password, 'utf8') > 72) {
            throw new common_1.BadRequestException('Mật khẩu tối đa 72 byte UTF-8.');
        }
        const normalizedEmail = email.trim().toLowerCase();
        const passwordHash = await bcrypt.hash(password, 12);
        let user;
        try {
            user = await this.repository.createUser(normalizedEmail, displayName.trim(), passwordHash, actorId);
        }
        catch (error) {
            if (this.isDuplicate(error))
                throw new common_1.ConflictException('Email đã được đăng ký.');
            throw error;
        }
        let verificationSent = false;
        if (this.mailer?.isConfigured()) {
            const otp = this.generateOtp();
            const otpHash = this.hashOtp('email_verification', user.id, normalizedEmail, otp);
            await this.repository.createEmailOtp(user.id, 'email_verification', otpHash, new Date(Date.now() + OTP_TTL_MS), OTP_MAX_ATTEMPTS);
            this.logOtp('stored', user.id);
            await this.mailer.sendVerificationOtp(normalizedEmail, otp);
            this.logOtp('sent', user.id);
            verificationSent = true;
        }
        return { id: user.id, email: user.email, display_name: user.display_name, verification_sent: verificationSent };
    }
    async verifyEmail(email, code) {
        try {
            return await this.verifyEmailCode(email, code);
        }
        catch (error) {
            if (!(error instanceof common_1.HttpException) || error.getStatus() >= 500) {
                this.logger.error('email_otp outcome=internal_error');
            }
            throw error;
        }
    }
    async verifyEmailCode(email, code) {
        const normalizedEmail = email.trim().toLowerCase();
        const trimmedCode = code.trim();
        if (!/^\d{6}$/.test(trimmedCode)) {
            this.logOtp('invalid_format');
            throw new common_1.BadRequestException({ code: 'OTP_INVALID', message: 'Mã OTP phải gồm đúng 6 chữ số.' });
        }
        const user = await this.repository.findCredentialsByEmail(normalizedEmail);
        if (!user) {
            this.logOtp('account_not_found');
            throw new common_1.BadRequestException({ code: 'OTP_INVALID', message: 'Mã OTP không đúng hoặc đã hết hạn.' });
        }
        if (user.email_verified_at !== null) {
            this.logOtp('already_verified', user.id);
            return { success: true, already_verified: true };
        }
        const record = await this.repository.findLatestPendingEmailOtp(user.id, 'email_verification');
        if (!record) {
            this.logOtp(await this.repository.emailOtpOutcome(user.id, 'email_verification'), user.id);
            throw new common_1.BadRequestException({ code: 'OTP_INVALID', message: 'Mã OTP không đúng hoặc đã hết hạn.' });
        }
        if (record.expires_at.getTime() <= Date.now()) {
            this.logOtp('expired', user.id, record.id);
            await this.repository.invalidatePendingEmailOtps(user.id, 'email_verification');
            throw new common_1.BadRequestException({ code: 'OTP_EXPIRED', message: 'Mã OTP đã hết hạn. Vui lòng yêu cầu gửi lại mã mới.' });
        }
        if (record.attempts >= record.max_attempts) {
            this.logOtp('attempt_limit', user.id, record.id);
            await this.repository.invalidatePendingEmailOtps(user.id, 'email_verification');
            throw new common_1.BadRequestException({
                code: 'OTP_TOO_MANY_ATTEMPTS',
                message: 'Bạn đã nhập sai quá số lần cho phép. Vui lòng yêu cầu mã mới.',
            });
        }
        const expectedHash = this.hashOtp('email_verification', user.id, normalizedEmail, trimmedCode);
        if (!this.safeEqualHex(expectedHash, record.code_hash)) {
            this.logOtp('wrong_code', user.id, record.id);
            const updated = await this.repository.incrementEmailOtpAttempt(record.id);
            const remaining = Math.max(0, updated.max_attempts - updated.attempts);
            if (remaining === 0) {
                throw new common_1.BadRequestException({
                    code: 'OTP_TOO_MANY_ATTEMPTS',
                    message: 'Bạn đã nhập sai quá số lần cho phép. Vui lòng yêu cầu mã mới.',
                });
            }
            throw new common_1.BadRequestException({
                code: 'OTP_INVALID',
                message: `Mã OTP không đúng. Còn ${remaining} lần thử.`,
            });
        }
        const consumed = await this.repository.consumeEmailOtp(record.id);
        if (!consumed) {
            this.logOtp(await this.repository.emailOtpOutcome(user.id, 'email_verification', record.id), user.id, record.id);
            throw new common_1.BadRequestException({ code: 'OTP_EXPIRED', message: 'Mã OTP đã hết hạn hoặc đã được sử dụng.' });
        }
        if (!(await this.repository.verifyEmail(user.id))) {
            this.logger.error('email_otp outcome=internal_error stage=update_email_verified');
            throw new common_1.BadRequestException('Không tìm thấy tài khoản.');
        }
        this.logOtp('verified', user.id, record.id);
        return { success: true };
    }
    async resendVerification(email) {
        if (!this.mailer?.isConfigured()) {
            throw new common_1.ServiceUnavailableException('Dịch vụ gửi email SMTP chưa được cấu hình.');
        }
        const normalizedEmail = email.trim().toLowerCase();
        const user = await this.repository.findCredentialsByEmail(normalizedEmail);
        if (!user || user.status !== 'active' || user.email_verified_at !== null) {
            return {
                success: true,
                message: 'Nếu tài khoản tồn tại và chưa xác minh, mã OTP mới đã được gửi.',
            };
        }
        const windowSince = new Date(Date.now() - OTP_RESEND_WINDOW_MS);
        const recent = await this.repository.countRecentEmailOtps(user.id, 'email_verification', windowSince);
        if (recent.latestCreatedAt &&
            Date.now() - recent.latestCreatedAt.getTime() < OTP_RESEND_COOLDOWN_MS) {
            throw new common_1.HttpException({ code: 'OTP_RESEND_COOLDOWN', message: 'Vui lòng đợi 60 giây trước khi yêu cầu gửi lại mã OTP.' }, common_1.HttpStatus.TOO_MANY_REQUESTS);
        }
        if (recent.count >= OTP_MAX_PER_WINDOW) {
            throw new common_1.HttpException({ code: 'OTP_RESEND_LIMIT', message: 'Bạn đã yêu cầu gửi lại mã quá nhiều lần. Vui lòng thử lại sau ít phút.' }, common_1.HttpStatus.TOO_MANY_REQUESTS);
        }
        const otp = this.generateOtp();
        const otpHash = this.hashOtp('email_verification', user.id, normalizedEmail, otp);
        await this.repository.createEmailOtp(user.id, 'email_verification', otpHash, new Date(Date.now() + OTP_TTL_MS), OTP_MAX_ATTEMPTS);
        this.logOtp('stored', user.id);
        await this.mailer.sendVerificationOtp(normalizedEmail, otp);
        this.logOtp('sent', user.id);
        return { success: true, message: 'Mã OTP xác minh mới đã được gửi đến email của bạn.' };
    }
    async forgotPassword(email) {
        if (!this.mailer?.isConfigured()) {
            throw new common_1.ServiceUnavailableException('Dịch vụ gửi email SMTP chưa được cấu hình.');
        }
        const genericMessage = 'Nếu email tồn tại trong hệ thống, mã OTP khôi phục đã được gửi.';
        const normalizedEmail = email.trim().toLowerCase();
        const user = await this.repository.findCredentialsByEmail(normalizedEmail);
        if (!user || user.status !== 'active') {
            return { success: true, message: genericMessage };
        }
        const windowSince = new Date(Date.now() - OTP_RESEND_WINDOW_MS);
        const recent = await this.repository.countRecentEmailOtps(user.id, 'password_reset', windowSince);
        const inCooldown = recent.latestCreatedAt && Date.now() - recent.latestCreatedAt.getTime() < OTP_RESEND_COOLDOWN_MS;
        if (inCooldown || recent.count >= OTP_MAX_PER_WINDOW) {
            return { success: true, message: genericMessage };
        }
        const otp = this.generateOtp();
        const otpHash = this.hashOtp('password_reset', user.id, normalizedEmail, otp);
        await this.repository.createEmailOtp(user.id, 'password_reset', otpHash, new Date(Date.now() + OTP_TTL_MS), OTP_MAX_ATTEMPTS);
        await this.mailer.sendPasswordResetOtp(normalizedEmail, otp);
        return { success: true, message: genericMessage };
    }
    async resetPassword(email, code, newPassword) {
        if (Buffer.byteLength(newPassword, 'utf8') > 72) {
            throw new common_1.BadRequestException('Mật khẩu tối đa 72 byte UTF-8.');
        }
        const consistentError = () => new common_1.BadRequestException({
            code: 'OTP_INVALID_OR_EXPIRED',
            message: 'Mã khôi phục không hợp lệ hoặc đã hết hạn.',
        });
        const normalizedEmail = email.trim().toLowerCase();
        const trimmedCode = code.trim();
        if (!/^\d{6}$/.test(trimmedCode)) {
            throw consistentError();
        }
        const user = await this.repository.findCredentialsByEmail(normalizedEmail);
        if (!user || user.status !== 'active') {
            throw consistentError();
        }
        const record = await this.repository.findLatestPendingEmailOtp(user.id, 'password_reset');
        if (!record) {
            throw consistentError();
        }
        if (record.expires_at.getTime() <= Date.now()) {
            await this.repository.invalidatePendingEmailOtps(user.id, 'password_reset');
            throw consistentError();
        }
        if (record.attempts >= record.max_attempts) {
            await this.repository.invalidatePendingEmailOtps(user.id, 'password_reset');
            throw consistentError();
        }
        const expectedHash = this.hashOtp('password_reset', user.id, normalizedEmail, trimmedCode);
        if (!this.safeEqualHex(expectedHash, record.code_hash)) {
            await this.repository.incrementEmailOtpAttempt(record.id);
            throw consistentError();
        }
        const consumed = await this.repository.consumeEmailOtp(record.id);
        if (!consumed) {
            throw consistentError();
        }
        await this.repository.resetPassword(user.id, await bcrypt.hash(newPassword, 12));
        return { success: true };
    }
    async login(email, password) {
        const user = await this.repository.findCredentialsByEmail(email.trim().toLowerCase());
        const validPassword = user ? await bcrypt.compare(password, user.password_hash) : false;
        if (!user || !validPassword) {
            throw new common_1.UnauthorizedException({
                code: 'INVALID_CREDENTIALS',
                message: 'Email hoặc mật khẩu không đúng.',
            });
        }
        const canLogin = await this.users.canLogin(user.id);
        if (!canLogin.allowed) {
            if (canLogin.reason === 'EMAIL_NOT_VERIFIED') {
                throw new common_1.UnauthorizedException({
                    code: 'EMAIL_NOT_VERIFIED',
                    message: 'Tài khoản chưa xác minh email. Vui lòng xác minh email để tiếp tục.',
                });
            }
            if (canLogin.reason === 'ACCOUNT_SUSPENDED') {
                throw new common_1.UnauthorizedException({
                    code: 'ACCOUNT_SUSPENDED',
                    message: 'Tài khoản đang bị tạm khóa. Vui lòng liên hệ quản trị viên.',
                });
            }
            if (canLogin.reason === 'ACCOUNT_DISABLED') {
                throw new common_1.UnauthorizedException({
                    code: 'ACCOUNT_DISABLED',
                    message: 'Tài khoản đã bị vô hiệu hóa.',
                });
            }
            throw new common_1.UnauthorizedException({
                code: 'ACCOUNT_UNAVAILABLE',
                message: 'Tài khoản hiện không thể đăng nhập.',
            });
        }
        await this.repository.updateLastLogin(user.id);
        const tokens = await this.issueTokens(user.id);
        await this.repository.createRefreshSession(user.id, this.hashToken(tokens.refresh_token), this.expirationDate('refreshTokenTtlSeconds'));
        return tokens;
    }
    async refresh(refreshToken) {
        const payload = await this.verifyRefresh(refreshToken);
        const oldHash = this.hashToken(refreshToken);
        const nextRefresh = await this.createRefreshToken(payload.sub);
        const access = await this.createAccessToken(payload.sub);
        const newHash = this.hashToken(nextRefresh.token);
        const rotated = await this.repository.rotateRefreshSession(oldHash, newHash, nextRefresh.expiresAt);
        if (!rotated)
            throw new common_1.UnauthorizedException('Refresh token is expired, revoked, or already used');
        return { access_token: access.token, refresh_token: nextRefresh.token, token_type: 'Bearer', expires_in: access.ttl };
    }
    async logout(userId, refreshToken) {
        const payload = await this.verifyRefresh(refreshToken);
        if (payload.sub !== userId)
            throw new common_1.UnauthorizedException('Refresh token does not belong to this account');
        await this.repository.revokeRefreshSession(this.hashToken(refreshToken));
        return { success: true };
    }
    async changePassword(userId, currentPassword, newPassword) {
        const user = await this.repository.findCredentialsById(userId);
        if (!user || !(await bcrypt.compare(currentPassword, user.password_hash))) {
            throw new common_1.BadRequestException('Current password is incorrect');
        }
        if (currentPassword === newPassword)
            throw new common_1.BadRequestException('New password must differ from current password');
        await this.repository.changePassword(userId, await bcrypt.hash(newPassword, 12));
        return { success: true };
    }
    async issueToolDelegation(userId, scope, sessionId, deviceId) {
        const canLogin = await this.users.canLogin(userId);
        if (!canLogin.allowed)
            throw new common_1.UnauthorizedException('Account cannot use tool delegation');
        if (deviceId !== undefined) {
            if (!this.devices)
                throw new common_1.UnauthorizedException('Device authorization is unavailable');
            await this.devices.getOwned(userId, deviceId);
        }
        const ttl = 60;
        const payload = {
            sub: userId, typ: 'tool_delegation', scope, sid: sessionId,
            aud: 'aiva-backend-tool-execution',
            ...(deviceId ? { did: deviceId } : {}), jti: (0, node_crypto_1.randomUUID)(),
        };
        return {
            delegation_token: await this.jwt.signAsync(payload, {
                secret: this.config.getOrThrow('auth.accessTokenSecret'),
                expiresIn: ttl, issuer: 'aiva-iot',
            }),
            token_type: 'Bearer',
            expires_in: ttl,
            scope,
            session_id: sessionId,
            ...(deviceId ? { device_id: deviceId } : {}),
        };
    }
    async issueDeviceToolDelegation(input) {
        if (this.config.get('DEVICE_AUTH_CONTRACT_APPROVED') !== 'true') {
            throw new common_1.UnauthorizedException('Device authorization contract is not approved');
        }
        if (this.consumedDeviceProofNonces.has(input.proofNonce))
            throw new common_1.UnauthorizedException('Device proof replay detected');
        this.consumedDeviceProofNonces.add(input.proofNonce);
        try {
            const principal = await this.devices?.verifyCredential(input.credential);
            if (!principal || principal.deviceUid !== input.deviceUid)
                throw new common_1.UnauthorizedException('Device proof invalid');
            const owner = await this.devices?.ownerForDevice(principal.deviceId);
            if (!owner)
                throw new common_1.UnauthorizedException('Device is not assigned');
            if (['task.query', 'task.create', 'task.update', 'reminder.query', 'reminder.create', 'reminder.update', 'reminder.delete', 'reminder.delivery'].includes(input.scope) && owner !== input.expectedOwner) {
                throw new common_1.UnauthorizedException('Device owner does not match the active session');
            }
            return await this.issueToolDelegation(owner, input.scope, input.sessionId, principal.deviceId);
        }
        catch (error) {
            this.consumedDeviceProofNonces.delete(input.proofNonce);
            const detail = error instanceof Error
                ? `${error.name}: ${error.message}\n${error.stack ?? ''}`
                : 'Unknown device delegation failure';
            this.logger?.error(`Device tool delegation failed: ${detail}`);
            throw error;
        }
    }
    async issueTokens(userId) {
        const [access, refresh] = await Promise.all([this.createAccessToken(userId), this.createRefreshToken(userId)]);
        return { access_token: access.token, refresh_token: refresh.token, token_type: 'Bearer', expires_in: access.ttl };
    }
    async createAccessToken(userId) {
        const ttl = this.config.getOrThrow('auth.accessTokenTtlSeconds');
        const payload = { sub: userId, typ: 'access' };
        return {
            token: await this.jwt.signAsync(payload, {
                secret: this.config.getOrThrow('auth.accessTokenSecret'),
                expiresIn: ttl,
                issuer: 'aiva-iot',
                audience: 'aiva-api',
            }),
            ttl,
        };
    }
    async createRefreshToken(userId) {
        const ttl = this.config.getOrThrow('auth.refreshTokenTtlSeconds');
        const payload = { sub: userId, typ: 'refresh', jti: (0, node_crypto_1.randomUUID)() };
        return {
            token: await this.jwt.signAsync(payload, {
                secret: this.config.getOrThrow('auth.refreshTokenSecret'),
                expiresIn: ttl,
                issuer: 'aiva-iot',
                audience: 'aiva-refresh',
            }),
            expiresAt: new Date(Date.now() + ttl * 1000),
        };
    }
    async verifyRefresh(token) {
        let payload;
        try {
            payload = await this.jwt.verifyAsync(token, {
                secret: this.config.getOrThrow('auth.refreshTokenSecret'),
                issuer: 'aiva-iot',
                audience: 'aiva-refresh',
            });
            if (payload.typ !== 'refresh' || !payload.sub || !payload.jti)
                throw new Error('Invalid refresh token');
        }
        catch {
            throw new common_1.UnauthorizedException('Invalid or expired refresh token');
        }
        const canLogin = await this.users.canLogin(payload.sub);
        if (!canLogin.allowed)
            throw new common_1.UnauthorizedException('This account cannot sign in');
        return payload;
    }
    generateOtp() {
        return (0, node_crypto_1.randomInt)(0, 1_000_000).toString().padStart(6, '0');
    }
    logOtp(outcome, userId, otpId) {
        this.logger.log(`email_otp outcome=${outcome}${userId ? ` user_id=${userId}` : ''}${otpId ? ` record_id=${otpId}` : ''}`);
    }
    hashOtp(purpose, userId, email, otp) {
        const secret = this.config.getOrThrow('auth.accessTokenSecret');
        return (0, node_crypto_1.createHmac)('sha256', secret).update(`${purpose}:${userId}:${email}:${otp}`).digest('hex');
    }
    safeEqualHex(a, b) {
        if (a.length !== b.length)
            return false;
        return (0, node_crypto_1.timingSafeEqual)(Buffer.from(a, 'hex'), Buffer.from(b, 'hex'));
    }
    hashToken(token) {
        return (0, node_crypto_1.createHash)('sha256').update(token).digest('hex');
    }
    expirationDate(key) {
        return new Date(Date.now() + this.config.getOrThrow(`auth.${key}`) * 1000);
    }
    isDuplicate(error) {
        return Boolean(error && typeof error === 'object' && 'code' in error && error.code === 'ER_DUP_ENTRY');
    }
};
exports.AuthService = AuthService;
exports.AuthService = AuthService = AuthService_1 = __decorate([
    (0, common_1.Injectable)(),
    __param(4, (0, common_1.Optional)()),
    __param(5, (0, common_1.Optional)()),
    __metadata("design:paramtypes", [auth_repository_1.AuthRepository,
        users_service_1.UsersService,
        jwt_1.JwtService,
        config_1.ConfigService,
        smtp_mailer_service_1.SmtpMailerService,
        devices_service_1.DevicesService])
], AuthService);
//# sourceMappingURL=auth.service.js.map