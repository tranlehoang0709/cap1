import { AuthenticatedUser } from '../auth/auth.types';
import { AiService } from './ai.service';
import { ChatDto, KeyDto, ModelDto, ModelPatchDto, PageDto, ProfileDto, ProviderDto, QuotaDto, ReplaceKeyDto } from './dto/ai.dto';
import { RenameConversationDto } from './dto/conversation.dto';
export declare class AiController {
    private readonly ai;
    constructor(ai: AiService);
    providers(): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    }[]>;
    models(id: string): Promise<{
        id: string;
        provider_id: string;
        model_code: any;
        capability: any;
        is_enabled: boolean;
    }[]>;
    provider(id: string, dto: ProviderDto): Promise<{
        id: string;
        code: string;
        name: string;
        is_enabled: boolean;
        health_status: string | null;
    }>;
    adminModels(): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    }[]>;
    createModel(dto: ModelDto): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    } | null>;
    updateModel(id: string, dto: ModelPatchDto): Promise<{
        id: string;
        provider_id: string;
        model_code: string;
        capability: string;
        is_enabled: boolean;
    }>;
    profile(u: AuthenticatedUser): Promise<import("./ai.repository").ProfileRow>;
    updateProfile(u: AuthenticatedUser, dto: ProfileDto): Promise<import("./ai.repository").ProfileRow>;
    keys(u: AuthenticatedUser): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    key(u: AuthenticatedUser, dto: KeyDto): Promise<{
        id: string;
        label: string;
        provider_id: string;
        secret_hint: string;
    }>;
    keyReplace(u: AuthenticatedUser, id: string, dto: ReplaceKeyDto): Promise<{
        secret_hint: string;
        id: string;
        provider_id: string;
        label: any;
        is_active: boolean;
    }>;
    revoke(u: AuthenticatedUser, id: string): Promise<{
        success: boolean;
    }>;
    systemKeys(): Promise<{
        id: string;
        provider_id: string;
        label: string;
        secret_hint: string | null;
        is_active: boolean;
        created_at: Date;
        revoked_at: Date | null;
    }[]>;
    systemKey(dto: KeyDto): Promise<{
        id: string;
        label: string;
        provider_id: string;
        secret_hint: string;
    }>;
    revokeSystemKey(id: string): Promise<{
        success: boolean;
    }>;
    chat(u: AuthenticatedUser, dto: ChatDto): Promise<{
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
    conversations(u: AuthenticatedUser, q: PageDto): Promise<{
        page: number;
        limit: number;
        total_pages: number;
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
    conversation(u: AuthenticatedUser, id: string): Promise<{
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
    rename(u: AuthenticatedUser, id: string, dto: RenameConversationDto): Promise<{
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
    close(u: AuthenticatedUser, id: string): Promise<{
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
    resume(u: AuthenticatedUser, id: string): Promise<{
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
    delete(u: AuthenticatedUser, id: string): Promise<{
        success: boolean;
    }>;
    deleteAiData(u: AuthenticatedUser): Promise<{
        success: boolean;
        deleted_conversations: number;
        revoked_api_keys: number;
    }>;
    quotas(u: AuthenticatedUser): Promise<{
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
    usage(u: AuthenticatedUser, from?: string, to?: string): Promise<{
        provider_id: string;
        requests: number;
        input_tokens: number;
        output_tokens: number;
        tokens: number;
    }[]>;
    usageTimeseries(u: AuthenticatedUser, from?: string, to?: string): Promise<{
        day: any;
        provider_id: string;
        requests: number;
        input_tokens: number;
        output_tokens: number;
        tokens: number;
    }[]>;
    adminQuotas(): Promise<{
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
    setQuota(dto: QuotaDto): Promise<{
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
    deleteQuota(id: string): Promise<{
        success: boolean;
    }>;
}
