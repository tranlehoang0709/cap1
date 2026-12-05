import { ConfigService } from '@nestjs/config';
export declare class SmtpMailerService {
    private readonly config;
    constructor(config: ConfigService);
    isConfigured(): boolean;
    sendVerificationOtp(email: string, otp: string): Promise<void>;
    sendPasswordResetOtp(email: string, otp: string): Promise<void>;
    sendMail(options: {
        to: string;
        subject: string;
        text: string;
    }): Promise<void>;
    private authenticateIfNeeded;
    private transmitMessage;
    private readSettings;
    private extractAddress;
    private waitConnect;
    private createLineReader;
    private command;
    private expectCode;
    private writeRaw;
}
