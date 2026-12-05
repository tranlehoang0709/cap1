import { Pool, PoolConnection } from 'mysql2/promise';
import { SeriesChanges } from '../personal-assistant/recurrence';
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
    editScope?: 'single' | 'series';
    description?: string;
    location?: string;
    occurrenceStart?: string;
    exceptionsPolicy?: 'keep' | 'apply';
};
export type SavedVoiceMutation = VoiceMutation & {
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
export declare function updateConflictSnapshot(conn: Pick<PoolConnection, 'execute'>, userId: string, id: string, start: Date, end: Date, scope?: string, lock?: boolean, original?: string, changes?: SeriesChanges): Promise<{
    has_conflict: boolean;
    conflicting_occurrences: number;
    total_occurrences: number;
    conflict_ratio: number;
    suggest_alternative: boolean;
    conflict_version: string;
}>;
export declare function executeVoiceMutation(pool: Pool, v: SavedVoiceMutation): Promise<{
    id: string;
    replay: boolean;
}>;
