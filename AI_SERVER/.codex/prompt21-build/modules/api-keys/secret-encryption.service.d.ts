import { ConfigService } from '@nestjs/config';
export declare class SecretEncryptionService {
    private readonly config;
    constructor(config: ConfigService);
    private key;
    encrypt(secret: string, context: string): string;
    decrypt(envelope: string, context: string): string;
}
