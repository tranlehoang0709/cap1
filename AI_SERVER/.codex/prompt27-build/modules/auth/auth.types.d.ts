import { RoleCode } from '../users/users.types';
export interface AuthenticatedUser {
    id: string;
    email: string;
    display_name: string;
    role: RoleCode;
}
export interface AccessTokenPayload {
    sub: string;
    typ: 'access';
}
export interface RefreshTokenPayload {
    sub: string;
    typ: 'refresh';
    jti: string;
}
export interface ToolDelegationPayload {
    sub: string;
    typ: 'tool_delegation';
    scope: 'schedule.query' | 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete' | 'planning.commit' | 'task.query' | 'task.create' | 'task.update' | 'reminder.query' | 'reminder.create' | 'reminder.update' | 'reminder.delete' | 'reminder.delivery';
    sid: string;
    aud: string;
    did?: string;
    jti?: string;
}
export interface TokenPair {
    access_token: string;
    refresh_token: string;
    token_type: 'Bearer';
    expires_in: number;
}
