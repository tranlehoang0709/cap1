import { Pool } from 'mysql2/promise';
export type VoiceMutation = {
    userId: string;
    deviceId: string;
    sessionId: string;
    operation: 'create' | 'update' | 'delete';
    operationId: string;
    eventId?: string;
    title?: string;
    startsAt?: string;
    endsAt?: string;
    timezone?: string;
    conflictVersion?: string;
    allowConflict?: boolean;
};
export type SavedVoiceMutation = VoiceMutation & {
    expectedVersion?: string;
    conflictVersion?: string;
};
export declare const eventVersionSql = "SHA2(JSON_ARRAY(title,description,start_at,end_at,timezone,recurrence_rule,updated_at,deleted_at),256)";
export declare const updateConflictSql = " FROM personal_events WHERE user_id=? AND id<>? AND deleted_at IS NULL AND start_at < ? AND COALESCE(end_at,start_at) > ? ORDER BY id";
export declare function conflictVersion(rows: {
    id: string;
    version: string;
}[]): string;
export declare function payloadText(v: VoiceMutation): string;
export declare function payloadHash(v: VoiceMutation): string;
export declare function verifyConfirmationProof(proof: string, v: VoiceMutation, secret: string): void;
export declare function executeVoiceMutation(pool: Pool, v: SavedVoiceMutation): Promise<{
    id: string;
    replay: boolean;
}>;
