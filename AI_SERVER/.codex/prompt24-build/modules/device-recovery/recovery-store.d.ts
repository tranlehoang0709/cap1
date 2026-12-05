import { ConfigService } from '@nestjs/config';
import { SecretEncryptionService } from '../api-keys/secret-encryption.service';
export interface BackupContent {
    version: 1;
    deviceId: string;
    formerUserId: string;
    displayName: string | null;
    assignment: {
        userId: string;
        pairingRequestId: string;
        assignedBy: string;
        assignedAt: string;
    };
}
export interface StoredBackup {
    uri: string;
    checksum: string;
    keyRef: string;
}
export declare class RecoveryStore {
    private readonly config;
    private readonly encryption;
    constructor(config: ConfigService, encryption: SecretEncryptionService);
    private directory;
    private name;
    createRecoveryBackup(content: BackupContent, operationId: string): Promise<StoredBackup>;
    read(backup: StoredBackup, deviceId: string, operationId: string): Promise<BackupContent>;
    remove(uri: string): Promise<void>;
    orphanCandidates(now: Date): Promise<string[]>;
}
