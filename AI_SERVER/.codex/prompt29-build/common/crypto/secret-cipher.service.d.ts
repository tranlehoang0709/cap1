import { ConfigService } from '@nestjs/config';
export declare class SecretCipherService {
    private readonly key;
    constructor(config: ConfigService);
    encrypt(plaintext: string): string;
    decrypt(payload: string): string;
}
