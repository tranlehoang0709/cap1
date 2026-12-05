import { Pool, RowDataPacket } from 'mysql2/promise';
export declare class AiRepository {
    private readonly pool;
    constructor(pool: Pool);
    providers(): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    }[]>;
    models(providerId: string): Promise<{
        id: string;
        provider_id: string;
        model_code: any;
        capability: any;
        is_enabled: boolean;
    }[]>;
    allModels(): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    }[]>;
    createModel(providerId: string, modelCode: string, capability: string, enabled: boolean): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    } | null>;
    updateModel(id: string, input: {
        model_code?: string;
        is_enabled?: boolean;
    }): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    } | null>;
    model(id: string): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    } | null>;
    compatibleModel(id: string, providerId: string): Promise<boolean>;
    provider(id: string): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    } | null>;
    setProvider(id: string, enabled: boolean, health: string | null): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    } | null>;
    private transaction;
    private readProfile;
    profile(userId: string): Promise<ProfileRow>;
    upsertProfile(userId: string, data: ProfileInput): Promise<ProfileRow>;
    createCredential(providerId: string, userId: string, label: string, encrypted: string, hint: string): Promise<string>;
    replaceCredential(id: string, userId: string, label: string, encrypted: string, hint: string): Promise<{
        id: string;
        provider_id: string;
        label: any;
        is_active: boolean;
    } | null>;
    listCredentials(userId: string): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    listSystemCredentials(): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    createSystemCredential(providerId: string, label: string, encrypted: string, hint: string): Promise<string>;
    revokeSystemCredential(id: string): Promise<boolean>;
    revokeCredential(id: string, userId: string): Promise<boolean>;
    providerEnabled(id: string): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    } | null>;
    quota(userId: string, providerId: string): Promise<QuotaRow>;
    quotas(userId: string | null): Promise<{
        id: string;
        user_id: string | null;
        provider_id: string | null;
        is_active: boolean;
        requests_per_minute: number | null;
        requests_per_day: number | null;
        tokens_per_month: string | null;
        created_at: Date;
        updated_at: Date;
        constructor: {
            name: "RowDataPacket";
        };
    }[]>;
    upsertQuota(userId: string | null, providerId: string | null, rpm: number | null, rpd: number | null, monthly: string | null): Promise<{
        id: string;
        user_id: string | null;
        provider_id: string | null;
        is_active: boolean;
        requests_per_minute: number | null;
        requests_per_day: number | null;
        tokens_per_month: string | null;
        created_at: Date;
        updated_at: Date;
        constructor: {
            name: "RowDataPacket";
        };
    }[]>;
    deactivateQuota(id: string): Promise<boolean>;
    useCount(userId: string, providerId: string, from: Date): Promise<number>;
    usageSince(userId: string, providerId: string, from: Date): Promise<{
        requests: number;
        tokens: number;
    }>;
    usageSummary(userId: string, from: Date, to: Date): Promise<{
        provider_id: string;
        requests: number;
        input_tokens: number;
        output_tokens: number;
        tokens: number;
    }[]>;
    createConversation(userId: string, title: string, providerId: string, content: string, response: string): Promise<{
        messages: {
            id: string;
            provider_id: string | null;
            role: string;
            content: string | null;
            created_at: Date;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
        id: string;
        user_id: string;
        device_id: string | null;
        channel: string;
        title: string | null;
        status: string;
        started_at: Date;
        ended_at: Date | null;
        constructor: {
            name: "RowDataPacket";
        };
    } | null>;
    conversation(id: string, userId: string): Promise<{
        messages: {
            id: string;
            provider_id: string | null;
            role: string;
            content: string | null;
            created_at: Date;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
        id: string;
        user_id: string;
        device_id: string | null;
        channel: string;
        title: string | null;
        status: string;
        started_at: Date;
        ended_at: Date | null;
        constructor: {
            name: "RowDataPacket";
        };
    } | null>;
    conversations(userId: string, page: number, limit: number): Promise<{
        items: {
            id: string;
            user_id: string;
            device_id: string | null;
            channel: string;
            title: string | null;
            status: string;
            started_at: Date;
            ended_at: Date | null;
            constructor: {
                name: "RowDataPacket";
            };
        }[];
        total: number;
    }>;
    deleteConversation(id: string, userId: string): Promise<boolean>;
    renameConversation(id: string, userId: string, title: string): Promise<boolean>;
    setConversationStatus(id: string, userId: string, status: 'active' | 'ended'): Promise<boolean>;
    deleteAllUserAiData(userId: string): Promise<{
        success: boolean;
        deleted_conversations: number;
        revoked_api_keys: number;
    }>;
    usageTimeseries(userId: string, from: Date, to: Date): Promise<{
        day: any;
        provider_id: string;
        requests: number;
        input_tokens: number;
        output_tokens: number;
        tokens: number;
    }[]>;
    getWebPersonalizationContext(userId: string): Promise<{
        profile: {
            assistant_name: string | null;
            system_prompt: string | null;
            language_code: string | null;
            voice_code: string | null;
        } | null;
        saveHistory: boolean;
        memories: {
            key: string;
            value: string;
            category: string | null;
        }[];
    }>;
    validateWebConversation(userId: string, conversationId: string): Promise<void>;
    persistWebChatTurn(userId: string, conversationId: string | undefined, userContent: string, assistantContent: string, saveHistory?: boolean): Promise<string | null>;
}
export interface ProfileInput {
    assistant_name: string | null;
    system_prompt: string | null;
    language_code: string | null;
    voice_code: string | null;
    preferred_provider_id: string | null;
    preferred_llm_model_id: string | null;
}
export interface ProfileRow extends RowDataPacket {
    user_id: string;
    assistant_name: string | null;
    system_prompt: string | null;
    language_code: string | null;
    voice_code: string | null;
    preferred_provider_id: string | null;
    preferred_llm_model_id: string | null;
    updated_at: Date;
}
interface QuotaRow extends RowDataPacket {
    requests_per_minute: number | null;
    requests_per_day: number | null;
    tokens_per_month: string | null;
}
export {};
