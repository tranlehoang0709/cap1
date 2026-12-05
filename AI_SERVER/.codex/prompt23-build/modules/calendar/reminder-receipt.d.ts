import { PoolConnection } from 'mysql2/promise';
export declare function deadlineReceiptTargets(connection: Pick<PoolConnection, 'execute'>, userId: string, deviceId: string): Promise<{
    truncated: boolean;
    items: {
        reminder_id: any;
        delivery_id: any;
        due_at: string | undefined;
        title: string;
        minutes: any;
    }[];
}>;
export declare function recordReminderReceipt(connection: PoolConnection, userId: string, reminderId: string | null, deliveryId: string, deviceId?: string, channel?: 'web' | 'deadline'): Promise<{
    reminderId: string;
    deliveryId: string;
    status: "acknowledged";
    acknowledgedAt: Date | null;
}>;
