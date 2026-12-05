import { AiProvidersService } from '../ai-providers/ai-providers.service';
import { AuthenticatedRequest } from '../auth/access-role.guard';
export declare class ApiKeysController {
    private readonly ai;
    constructor(ai: AiProvidersService);
    list(r: AuthenticatedRequest): Promise<{
        credentials: {
            id: string;
            providerId: string;
            label: string;
            secretHint: string;
            isActive: boolean;
        }[];
    }>;
    save(r: AuthenticatedRequest, b: unknown): Promise<{
        id: string;
        providerId: string;
        label: string;
        secretHint: string;
        isActive: boolean;
    }>;
    replace(r: AuthenticatedRequest, id: string, b: unknown): Promise<{
        id: string;
        providerId: string;
        label: string;
        secretHint: string;
        isActive: boolean;
    }>;
    revoke(r: AuthenticatedRequest, id: string): Promise<{
        id: string;
        isActive: boolean;
    }>;
}
export declare class SystemApiKeysController {
    private readonly ai;
    constructor(ai: AiProvidersService);
    list(r: AuthenticatedRequest): Promise<{
        credentials: {
            id: string;
            providerId: string;
            label: string;
            secretHint: string;
            isActive: boolean;
        }[];
    }>;
    save(r: AuthenticatedRequest, b: unknown): Promise<{
        id: string;
        providerId: string;
        label: string;
        secretHint: string;
        isActive: boolean;
    }>;
    replace(r: AuthenticatedRequest, id: string, b: unknown): Promise<{
        id: string;
        providerId: string;
        label: string;
        secretHint: string;
        isActive: boolean;
    }>;
    revoke(r: AuthenticatedRequest, id: string): Promise<{
        id: string;
        isActive: boolean;
    }>;
}
