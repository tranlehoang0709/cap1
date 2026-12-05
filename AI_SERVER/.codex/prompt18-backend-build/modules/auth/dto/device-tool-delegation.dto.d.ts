export declare class DeviceToolDelegationDto {
    device_uid: string;
    credential: string;
    session_id: string;
    proof_nonce: string;
    scope: 'schedule.query' | 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete' | 'planning.commit' | 'task.query' | 'task.create' | 'task.update' | 'reminder.query' | 'reminder.create' | 'reminder.update' | 'reminder.delete' | 'reminder.delivery';
    expected_owner?: string;
}
