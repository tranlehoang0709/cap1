import { ConfigService } from '@nestjs/config';
import { AiProvidersRepository, AITransaction } from './ai-providers.repository';
import { Profile, Scope } from './ai.dto';
import { CurrentUser } from '../auth/access-role.guard';
import { SecretEncryptionService } from '../api-keys/secret-encryption.service';
export declare class AiProvidersService {
    private readonly repo;
    private readonly crypto;
    private readonly config;
    constructor(repo: AiProvidersRepository, crypto: SecretEncryptionService, config: ConfigService);
    database<T>(work: (tx: AITransaction) => Promise<T>): Promise<T>;
    activeUser(tx: AITransaction, userId: string, role?: string): Promise<import("../users/users.types").PublicUser>;
    private actor;
    private systemAllowed;
    private effectiveScope;
    private provider;
    private model;
    private decryptSecret;
    checkProviderPermission(tx: AITransaction, userId: string, providerId: string, modelId: string | null, scope?: Scope): Promise<{
        provider: import("./ai-providers.repository").Provider;
        model: import("./ai-providers.repository").Model;
        credentialScope: "NONE";
        credentialSource: "NONE";
        credentialReference: null;
    } | {
        provider: import("./ai-providers.repository").Provider;
        model: import("./ai-providers.repository").Model;
        credentialScope: "SYSTEM";
        credentialSource: "ENV_SYSTEM";
        credentialReference: null;
    } | {
        provider: import("./ai-providers.repository").Provider;
        model: import("./ai-providers.repository").Model;
        credentialScope: "USER" | "SYSTEM";
        credentialSource: "BACKEND";
        credentialReference: {
            id: string;
            providerId: string;
        };
    }>;
    resolveAIConfiguration(body: unknown): Promise<{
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
        profile: Profile;
        credentialScope: "USER" | "SYSTEM" | "NONE";
        credentialSource: "NONE" | "ENV_SYSTEM" | "BACKEND";
        credentialReference: {
            id: string;
            providerId: string;
        } | null;
    }>;
    verifyInternalUserDevice(body: unknown): Promise<{
        userId: string;
        deviceId: string;
    }>;
    listAvailableProviders(actor: CurrentUser): Promise<{
        providers: {
            models: import("./ai-providers.repository").Model[];
            id: string;
            code: string;
            name: string;
            isEnabled: number;
        }[];
    }>;
    startTurn(body: unknown): Promise<{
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
    completeTurn(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
    }>;
    recordUserMessage(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
        recorded: boolean;
    }>;
    recordAssistantMessage(body: unknown): Promise<{
        conversationId: string;
        sessionId: string;
        saved: boolean;
        recorded: boolean;
    }>;
    private recordMessage;
    getAIProfile(actor: CurrentUser): Promise<{
        credentialScope: Scope;
        assistantName: string | null;
        systemPrompt: string | null;
        preferredProviderId: string | null;
        preferredLlmModelId: string | null;
        languageCode: string | null;
        voiceCode: string | null;
    }>;
    updateAIProfile(actor: CurrentUser, body: unknown): Promise<{
        credentialScope: Scope;
        assistantName: string | null;
        systemPrompt: string | null;
        preferredProviderId: string | null;
        preferredLlmModelId: string | null;
        languageCode: string | null;
        voiceCode: string | null;
    }>;
    updateProviderSettings(actor: CurrentUser, providerId: string, body: unknown): Promise<{
        id: string;
        isEnabled: {};
    }>;
    private credentialOwner;
    listCredentialMetadata(actor: CurrentUser, scope: Scope): Promise<{
        credentials: {
            id: string;
            providerId: string;
            label: string;
            secretHint: string;
            isActive: boolean;
        }[];
    }>;
    saveApiCredential(actor: CurrentUser, scope: Scope, body: unknown, credentialId?: string): Promise<{
        id: string;
        providerId: string;
        label: string;
        secretHint: string;
        isActive: boolean;
    }>;
    revokeApiCredential(actor: CurrentUser, scope: Scope, credentialId: string): Promise<{
        id: string;
        isActive: boolean;
    }>;
}
