import { AuthenticatedRequest } from '../auth/access-role.guard';
import { OwnershipService } from './ownership.service';
export declare class UserDevicesController {
    private readonly ownership;
    constructor(ownership: OwnershipService);
    list(req: AuthenticatedRequest): Promise<{
        devices: import("./ownership.repository").OwnedDevice[];
        total: number;
    }>;
    detail(req: AuthenticatedRequest, id: string): Promise<import("./ownership.repository").OwnedDevice>;
    rename(req: AuthenticatedRequest, id: string, body: unknown): Promise<{
        id: string;
        displayName: string;
    }>;
}
export declare class DashboardAccessController {
    private readonly ownership;
    constructor(ownership: OwnershipService);
    access(req: AuthenticatedRequest): Promise<{
        allowed: boolean;
        reason: string | null;
    }>;
}
export declare class InternalDevicesController {
    private readonly ownership;
    constructor(ownership: OwnershipService);
    authorize(body: unknown): Promise<{
        allowed: true;
        deviceId: string;
        ownerUserId: string;
    }>;
    personalMemory(body: unknown, req: AuthenticatedRequest): Promise<{
        saved: boolean;
        name: any;
        residence: any;
        items: {
            key: string;
            value: string;
            id: string;
            updated_at: string;
        }[];
        habitMetadata: {
            [k: string]: {
                period: string | null;
                time: string | null;
                frequency: string | null;
                recurrence: string | null;
            };
        };
    }>;
    deletePersonalMemory(body: unknown): Promise<{
        deleted: true;
        memory_id: string;
    }>;
    reminderReceipt(body: unknown): Promise<{
        reminderId: string;
        deliveryId: string;
        status: "acknowledged";
        acknowledgedAt: Date | null;
    }>;
    heartbeat(body: unknown): Promise<{
        accepted: false;
        deviceId: string;
        lastSeenAt: string | null;
        reason: "STALE_OR_DUPLICATE";
    } | {
        accepted: true;
        deviceId: string;
        lastSeenAt: string;
        reason?: undefined;
    }>;
}
export declare class InternalMemoryUpdateController {
    private readonly ownership;
    constructor(ownership: OwnershipService);
    update(body: unknown): Promise<{
        updated: true;
        memory_id: string;
        memory_type: string;
        content: string;
    }>;
}
