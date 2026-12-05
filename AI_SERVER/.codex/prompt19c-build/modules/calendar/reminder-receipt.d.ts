import { PoolConnection } from 'mysql2/promise';
export declare function recordReminderReceipt(connection: PoolConnection, userId: string, reminderId: string, deliveryId: string, deviceId?: string): Promise<{
    reminderId: string;
    deliveryId: string;
    status: "acknowledged";
    acknowledgedAt: Date | null;
}>;
