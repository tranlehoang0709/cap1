import { Pool, PoolConnection, RowDataPacket } from 'mysql2/promise';
import { SeriesChanges } from '../personal-assistant/recurrence';
export type VoiceMutation = {
    recurrenceRule?: string;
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
    editScope?: 'single' | 'series';
    description?: string;
    location?: string;
    occurrenceStart?: string;
    exceptionsPolicy?: 'keep' | 'apply';
};
export type SavedVoiceMutation = VoiceMutation & {
    recurrenceRule?: string;
    expectedVersion?: string;
    conflictVersion?: string;
    exceptionsPolicy?: 'keep' | 'apply';
};
export declare const eventVersionSql = "SHA2(JSON_ARRAY(title,description,location,start_at,end_at,timezone,recurrence_rule,recurrence_exceptions,status,updated_at,deleted_at),256)";
export declare function conflictVersion(rows: {
    id: string;
    version: string;
}[]): string;
export declare function payloadText(v: VoiceMutation): string;
export declare function payloadHash(v: VoiceMutation): string;
export declare function verifyConfirmationProof(proof: string, v: VoiceMutation, secret: string): void;
export declare function voiceMutationInput(userId: string, deviceId: string, sessionId: string, scope: string, body: any): SavedVoiceMutation;
export declare function readVoiceReceipt(pool: Pool, v: SavedVoiceMutation): Promise<{
    status: string;
    execution_id?: undefined;
    data?: undefined;
} | {
    status: string;
    execution_id: string;
    data: {
        id: string;
        replay: boolean;
    };
}>;
export declare function deleteCalendarTarget(conn: Pick<PoolConnection, 'execute'>, userId: string, row: Record<string, any>, scope?: 'single' | 'series', original?: string, apply?: boolean): Promise<{
    recurrence_exceptions?: import("../personal-assistant/recurrence").OccurrenceExceptions | undefined;
    scope: "series" | "single";
    occurrence_start: string | undefined;
    queued_deliveries: number;
    reminder_ids: string[];
    delivery_version: string;
}>;
export declare function executeCalendarDelete(pool: Pool, userId: string, id: string, scope?: 'single' | 'series', original?: string, expectedVersion?: string, preview?: boolean): Promise<{
    id: string;
    success: true;
    scope: "series" | "single";
    occurrence_start: string | undefined;
    queued_deliveries: number;
}>;
export declare function createConflictSnapshot(rows: RowDataPacket[], start: Date, end: Date, recurrenceRule?: string, timezone?: string): {
    has_conflict: boolean;
    conflicting_occurrences: number;
    total_occurrences: number;
    conflict_ratio: number;
    suggest_alternative: boolean;
    conflict_version: string;
};
export declare function updateConflictSnapshot(conn: Pick<PoolConnection, 'execute'>, userId: string, id: string, start: Date, end: Date, scope?: string, lock?: boolean, original?: string, changes?: SeriesChanges): Promise<{
    has_conflict: boolean;
    conflicting_occurrences: number;
    total_occurrences: number;
    conflict_ratio: number;
    suggest_alternative: boolean;
    conflict_version: string;
}>;
export declare function executeVoiceMutation(pool: Pool, v: SavedVoiceMutation): Promise<{
    queued_deliveries?: any;
    id: string;
    replay: boolean;
}>;
