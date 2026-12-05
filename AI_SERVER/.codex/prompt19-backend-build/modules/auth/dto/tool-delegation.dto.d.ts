export declare class ToolDelegationDto {
    scope: 'schedule.query' | 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete';
    session_id: string;
    device_id?: string;
}
