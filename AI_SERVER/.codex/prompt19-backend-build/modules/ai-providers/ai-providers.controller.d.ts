import { AiProvidersService } from './ai-providers.service';
import { AuthenticatedRequest } from '../auth/access-role.guard';
export declare class AiProvidersController {
    private readonly ai;
    constructor(ai: AiProvidersService);
    list(req: AuthenticatedRequest): Promise<{
        providers: {
            models: import("./ai-providers.repository").Model[];
            id: string;
            code: string;
            name: string;
            isEnabled: number;
        }[];
    }>;
}
export declare class AdminProvidersController {
    private readonly ai;
    constructor(ai: AiProvidersService);
    update(req: AuthenticatedRequest, id: string, body: unknown): Promise<{
        id: string;
        isEnabled: {};
    }>;
}
