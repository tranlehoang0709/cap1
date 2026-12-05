import { ConfigService } from '@nestjs/config';
import { AiRepository, ProfileInput } from './ai.repository';
import { SecretCipherService } from '../../common/crypto/secret-cipher.service';
import { AuthService } from '../auth/auth.service';
export declare class AiService {
    private readonly repo;
    private readonly cipher;
    private readonly config;
    private readonly auth?;
    constructor(repo: AiRepository, cipher: SecretCipherService, config?: ConfigService, auth?: AuthService | undefined);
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
    adminModels(): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    }[]>;
    createModel(providerId: string, modelCode: string, capability: 'llm' | 'stt' | 'tts', enabled: boolean): Promise<{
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
    }>;
    setProvider(id: string, enabled: boolean, health: string | null): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    }>;
    profile(userId: string): Promise<import("./ai.repository").ProfileRow>;
    updateProfile(userId: string, input: ProfileInput): Promise<import("./ai.repository").ProfileRow>;
    addKey(userId: string, providerId: string, label: string, secret: string): Promise<{
        id: string;
        label: string;
        provider_id: string;
        secret_hint: string;
    }>;
    replaceKey(userId: string, id: string, label: string, secret: string): Promise<{
        secret_hint: string;
        id: string;
        provider_id: string;
        label: any;
        is_active: boolean;
    }>;
    keys(userId: string): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    systemKeys(): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    addSystemKey(providerId: string, label: string, secret: string): Promise<{
        id: string;
        label: string;
        provider_id: string;
        secret_hint: string;
    }>;
    revokeSystemKey(id: string): Promise<{
        success: boolean;
    }>;
    revokeKey(userId: string, id: string): Promise<{
        success: boolean;
    }>;
    chat(userId: string, content: string, providerId?: string, conversationId?: string): Promise<{
        usage?: {
            input_tokens: number;
            output_tokens: number;
        } | undefined;
        conversation_id?: string | undefined;
        content: string;
    } | {
        conversation_id?: string | undefined;
        content: string;
        tool: {} | null;
        grounded: boolean;
    }>;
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
    usage(userId: string, from: Date, to: Date): Promise<{
        provider_id: string;
        requests: number;
        input_tokens: number;
        output_tokens: number;
        tokens: number;
    }[]>;
    setQuota(userId: string | null, providerId: string | null, rpm: number | null, rpd: number | null, monthly: string | null): Promise<{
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
    deactivateQuota(id: string): Promise<{
        success: boolean;
    }>;
    conversation(userId: string, id: string): Promise<{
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
    }>;
    renameConversation(userId: string, id: string, title: string): Promise<{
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
    closeConversation(userId: string, id: string): Promise<{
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
    resumeConversation(userId: string, id: string): Promise<{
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
    deleteConversation(userId: string, id: string): Promise<{
        success: boolean;
    }>;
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
}
