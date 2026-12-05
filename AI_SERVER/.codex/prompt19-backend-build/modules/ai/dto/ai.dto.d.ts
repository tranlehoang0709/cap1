export declare class ProviderDto {
    is_enabled: boolean;
    health_status?: string;
}
export declare class ProfileDto {
    assistant_name?: string;
    system_prompt?: string;
    language_code?: string;
    voice_code?: string;
    preferred_provider_id?: string;
    preferred_llm_model_id?: string;
}
export declare class KeyDto {
    label: string;
    secret: string;
    provider_id: string;
}
export declare class ReplaceKeyDto {
    label: string;
    secret: string;
}
export declare class ModelDto {
    provider_id: string;
    model_code: string;
    capability: 'llm' | 'stt' | 'tts';
    is_enabled: boolean;
}
export declare class ModelPatchDto {
    model_code?: string;
    is_enabled?: boolean;
}
export declare class ChatDto {
    content: string;
    provider_id?: string;
    conversation_id?: string;
}
export declare class PageDto {
    page: number;
    limit: number;
}
export declare class QuotaDto {
    user_id?: string;
    provider_id?: string;
    requests_per_minute?: number;
    requests_per_day?: number;
    tokens_per_month?: string;
}
