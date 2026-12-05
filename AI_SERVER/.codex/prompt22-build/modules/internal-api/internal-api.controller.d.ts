import { InternalApiService } from './internal-api.service';
declare class SessionDto {
    conversation_id: string;
    device_id?: string;
    ai_server_instance_id?: string;
    status?: string;
}
declare class SessionUpdateDto {
    status: string;
    error_code?: string;
}
declare class UsageDto {
    user_id: string;
    provider_id: string;
    conversation_id?: string;
    ai_session_id?: string;
    request_kind: string;
    input_tokens?: number;
    output_tokens?: number;
    duration_ms?: number;
    status?: string;
    model_id?: string;
    credential_id?: string;
}
export declare class InternalApiController {
    private readonly service;
    constructor(service: InternalApiService);
    createSession(dto: SessionDto): Promise<import("mysql2").RowDataPacket>;
    updateSession(id: string, dto: SessionUpdateDto): Promise<import("mysql2").RowDataPacket>;
    usage(dto: UsageDto): Promise<{
        id: string;
    }>;
}
export {};
