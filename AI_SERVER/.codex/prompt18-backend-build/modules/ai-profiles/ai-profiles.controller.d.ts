import { AiProvidersService } from '../ai-providers/ai-providers.service';
import { AuthenticatedRequest } from '../auth/access-role.guard';
import { PersonalAssistantService } from '../personal-assistant/personal-assistant.service';
export declare class InternalAIConfigController {
    private readonly ai;
    private readonly pa;
    constructor(ai: AiProvidersService, pa: PersonalAssistantService);
    resolve(body: unknown, response: {
        setHeader(name: string, value: string): unknown;
    }): Promise<{
        credential?: string | null | undefined;
        userId: string;
        userDisplayName: string | null;
        provider: {
            id: string;
            code: string;
            name: string;
        };
        model: {
            id: string;
            modelCode: string;
            capability: string;
        };
        profile: import("../ai-providers/ai.dto").Profile;
        credentialScope: "USER" | "SYSTEM" | "NONE";
        credentialSource: "NONE" | "ENV_SYSTEM" | "BACKEND";
        credentialReference: {
            id: string;
            providerId: string;
        } | null;
    }>;
    start(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        history: {
            role: "user" | "assistant";
            content: string;
        }[];
    } | {
        conversationId: string;
        sessionId: string;
        history?: undefined;
    }>;
    userMessage(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
        recorded: boolean;
    }>;
    assistantMessage(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
        recorded: boolean;
    }>;
    complete(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
    }>;
    memoryContext(body: unknown): Promise<{
        userId: string;
        items: {
            key: string;
            value: string;
            category: string | null;
            updatedAt: string;
        }[];
    }>;
    upsertMemories(body: unknown): Promise<{
        userId: string;
        saved: {
            key: string;
            updatedAt: string;
        }[];
    }>;
}
export declare class AiProfilesController {
    private readonly ai;
    constructor(ai: AiProvidersService);
    get(req: AuthenticatedRequest): Promise<{
        credentialScope: import("../ai-providers/ai.dto").Scope;
        assistantName: string | null;
        systemPrompt: string | null;
        preferredProviderId: string | null;
        preferredLlmModelId: string | null;
        languageCode: string | null;
        voiceCode: string | null;
    }>;
    update(req: AuthenticatedRequest, body: unknown): Promise<{
        credentialScope: import("../ai-providers/ai.dto").Scope;
        assistantName: string | null;
        systemPrompt: string | null;
        preferredProviderId: string | null;
        preferredLlmModelId: string | null;
        languageCode: string | null;
        voiceCode: string | null;
    }>;
}
