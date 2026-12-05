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
Object.defineProperty(exports, "__esModule", { value: true });
exports.SmtpMailerService = void 0;
const common_1 = require("@nestjs/common");
const config_1 = require("@nestjs/config");
const node_crypto_1 = require("node:crypto");
const net = __importStar(require("node:net"));
const tls = __importStar(require("node:tls"));
let SmtpMailerService = class SmtpMailerService {
    config;
    constructor(config) {
        this.config = config;
    }
    isConfigured() {
        const s = this.readSettings();
        if (!s.host || !s.from)
            return false;
        if ((s.user && !s.pass) || (!s.user && s.pass))
            return false;
        return true;
    }
    async sendVerificationOtp(email, otp) {
        await this.sendMail({
            to: email,
            subject: '[AIVA-IoT] Mã xác minh email của bạn',
            text: [
                'Xin chào,',
                '',
                `Mã xác minh email AIVA-IoT của bạn là: ${otp}`,
                'Mã có hiệu lực trong 5 phút và chỉ sử dụng một lần.',
                '',
                'Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email.',
            ].join('\r\n'),
        });
    }
    async sendPasswordResetOtp(email, otp) {
        await this.sendMail({
            to: email,
            subject: '[AIVA-IoT] Mã khôi phục mật khẩu',
            text: [
                'Xin chào,',
                '',
                `Mã khôi phục mật khẩu AIVA-IoT của bạn là: ${otp}`,
                'Mã có hiệu lực trong 5 phút và chỉ sử dụng một lần.',
                '',
                'Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này.',
            ].join('\r\n'),
        });
    }
    async sendMail(options) {
        const settings = this.readSettings();
        if (!this.isConfigured()) {
            throw new common_1.ServiceUnavailableException('Dịch vụ gửi email SMTP chưa được cấu hình.');
        }
        const envelopeFrom = this.extractAddress(settings.from);
        const envelopeTo = this.extractAddress(options.to);
        if (!envelopeFrom || !envelopeTo) {
            throw new common_1.ServiceUnavailableException('Cấu hình địa chỉ email SMTP không hợp lệ.');
        }
        const ehloHost = 'aiva-iot.local';
        let socket = settings.secure
            ? tls.connect({ host: settings.host, port: settings.port, servername: settings.host })
            : net.createConnection({ host: settings.host, port: settings.port });
        socket.setTimeout(10_000);
        try {
            await this.waitConnect(socket, settings.secure);
            const reader = this.createLineReader(socket);
            await this.expectCode(reader, [220]);
            let ehlo = await this.command(socket, reader, `EHLO ${ehloHost}`, [250]);
            if (!settings.secure && ehlo.some((line) => /\bSTARTTLS\b/i.test(line))) {
                await this.command(socket, reader, 'STARTTLS', [220]);
                socket.removeAllListeners('data');
                socket.removeAllListeners('error');
                socket.removeAllListeners('timeout');
                socket.removeAllListeners('close');
                const upgraded = tls.connect({ socket, servername: settings.host });
                upgraded.setTimeout(10_000);
                await this.waitConnect(upgraded, true);
                socket = upgraded;
                const tlsReader = this.createLineReader(socket);
                ehlo = await this.command(socket, tlsReader, `EHLO ${ehloHost}`, [250]);
                await this.authenticateIfNeeded(socket, tlsReader, settings, ehlo);
                await this.transmitMessage(socket, tlsReader, envelopeFrom, envelopeTo, settings.from, options);
                return;
            }
            await this.authenticateIfNeeded(socket, reader, settings, ehlo);
            await this.transmitMessage(socket, reader, envelopeFrom, envelopeTo, settings.from, options);
        }
        catch (error) {
            if (error instanceof common_1.ServiceUnavailableException)
                throw error;
            throw new common_1.ServiceUnavailableException('Không thể gửi email qua máy chủ SMTP.');
        }
        finally {
            socket.destroy();
        }
    }
    async authenticateIfNeeded(socket, reader, settings, ehloLines) {
        if (!settings.user && !settings.pass)
            return;
        const authCaps = ehloLines.find((line) => /\bAUTH\b/i.test(line)) ?? '';
        if (/\bPLAIN\b/i.test(authCaps) || !/\bLOGIN\b/i.test(authCaps)) {
            const token = Buffer.from(`\0${settings.user}\0${settings.pass}`, 'utf8').toString('base64');
            await this.command(socket, reader, `AUTH PLAIN ${token}`, [235]);
            return;
        }
        await this.command(socket, reader, 'AUTH LOGIN', [334]);
        await this.command(socket, reader, Buffer.from(settings.user, 'utf8').toString('base64'), [334]);
        await this.command(socket, reader, Buffer.from(settings.pass, 'utf8').toString('base64'), [235]);
    }
    async transmitMessage(socket, reader, envelopeFrom, envelopeTo, headerFrom, options) {
        await this.command(socket, reader, `MAIL FROM:<${envelopeFrom}>`, [250]);
        await this.command(socket, reader, `RCPT TO:<${envelopeTo}>`, [250, 251]);
        await this.command(socket, reader, 'DATA', [354]);
        const encodedSubject = `=?UTF-8?B?${Buffer.from(options.subject, 'utf8').toString('base64')}?=`;
        const domain = envelopeFrom.split('@')[1] || 'aiva-iot.local';
        const rawMessage = [
            `From: ${headerFrom}`,
            `To: <${envelopeTo}>`,
            `Subject: ${encodedSubject}`,
            `Date: ${new Date().toUTCString()}`,
            `Message-ID: <${(0, node_crypto_1.randomUUID)()}@${domain}>`,
            'MIME-Version: 1.0',
            'Content-Type: text/plain; charset=UTF-8',
            'Content-Transfer-Encoding: 8bit',
            '',
            options.text,
        ]
            .join('\r\n')
            .replace(/^\./gm, '..');
        await this.writeRaw(socket, `${rawMessage}\r\n.\r\n`);
        await this.expectCode(reader, [250]);
        await this.command(socket, reader, 'QUIT', [221]).catch(() => undefined);
    }
    readSettings() {
        const host = (this.config.get('smtp.host') ?? '').trim();
        const port = Number(this.config.get('smtp.port') ?? 587);
        const secure = Boolean(this.config.get('smtp.secure') ?? false);
        const user = (this.config.get('smtp.user') ?? '').trim();
        const pass = this.config.get('smtp.pass') ?? '';
        const from = (this.config.get('smtp.from') ?? '').trim();
        return { host, port, secure, user, pass, from };
    }
    extractAddress(input) {
        const match = input.match(/<([^<>\s]+@[^<>\s]+)>/);
        const raw = (match ? match[1] : input).trim();
        if (!/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(raw))
            return '';
        return raw;
    }
    waitConnect(socket, secure) {
        return new Promise((resolve, reject) => {
            const event = secure ? 'secureConnect' : 'connect';
            const onConnect = () => {
                cleanup();
                resolve();
            };
            const onError = (err) => {
                cleanup();
                reject(err);
            };
            const onTimeout = () => {
                cleanup();
                reject(new Error('SMTP connection timed out'));
            };
            const cleanup = () => {
                socket.off(event, onConnect);
                socket.off('error', onError);
                socket.off('timeout', onTimeout);
            };
            socket.once(event, onConnect);
            socket.once('error', onError);
            socket.once('timeout', onTimeout);
        });
    }
    createLineReader(socket) {
        let buffer = '';
        const queuedLines = [];
        let pendingResolve = null;
        let pendingReject = null;
        let terminalError = null;
        socket.on('data', (chunk) => {
            buffer += chunk.toString('utf8');
            let idx;
            while ((idx = buffer.indexOf('\n')) !== -1) {
                const line = buffer.slice(0, idx).replace(/\r$/, '');
                buffer = buffer.slice(idx + 1);
                if (pendingResolve) {
                    const resolve = pendingResolve;
                    pendingResolve = null;
                    pendingReject = null;
                    resolve(line);
                }
                else {
                    queuedLines.push(line);
                }
            }
        });
        const fail = (err) => {
            terminalError = err;
            if (pendingReject) {
                const reject = pendingReject;
                pendingResolve = null;
                pendingReject = null;
                reject(err);
            }
        };
        socket.on('error', fail);
        socket.on('timeout', () => fail(new Error('SMTP socket timeout')));
        socket.on('close', () => fail(new Error('SMTP connection closed unexpectedly')));
        const nextLine = () => {
            if (queuedLines.length > 0)
                return Promise.resolve(queuedLines.shift());
            if (terminalError)
                return Promise.reject(terminalError);
            return new Promise((resolve, reject) => {
                pendingResolve = resolve;
                pendingReject = reject;
            });
        };
        return async () => {
            const lines = [];
            while (true) {
                const line = await nextLine();
                lines.push(line);
                const match = line.match(/^(\d{3})([ -])/);
                if (!match)
                    throw new Error(`Invalid SMTP response: ${line}`);
                if (match[2] === ' ') {
                    return { code: Number(match[1]), lines };
                }
            }
        };
    }
    async command(socket, reader, line, expectedCodes) {
        await this.writeRaw(socket, `${line}\r\n`);
        return this.expectCode(reader, expectedCodes);
    }
    async expectCode(reader, expectedCodes) {
        const response = await reader();
        if (!expectedCodes.includes(response.code)) {
            throw new Error(`Unexpected SMTP status ${response.code}`);
        }
        return response.lines;
    }
    writeRaw(socket, payload) {
        return new Promise((resolve, reject) => {
            socket.write(payload, 'utf8', (err) => (err ? reject(err) : resolve()));
        });
    }
};
exports.SmtpMailerService = SmtpMailerService;
exports.SmtpMailerService = SmtpMailerService = __decorate([
    (0, common_1.Injectable)(),
    __metadata("design:paramtypes", [config_1.ConfigService])
], SmtpMailerService);
//# sourceMappingURL=smtp-mailer.service.js.map