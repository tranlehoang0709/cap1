import { ConfigService } from '@nestjs/config';
import { MemoryUpdateConfirmationBinding, MemoryUpdateConfirmationVerifier } from './memory-update-confirmation';
export declare class MemoryConfirmationService implements MemoryUpdateConfirmationVerifier {
    private readonly config;
    private readonly consumed;
    constructor(config: ConfigService);
    verifyAndConsume(proof: string, binding: MemoryUpdateConfirmationBinding): Promise<boolean>;
}
