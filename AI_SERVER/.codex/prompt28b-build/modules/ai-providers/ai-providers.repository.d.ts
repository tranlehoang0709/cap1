import { Pool, PoolConnection } from 'mysql2/promise';
import { UsersRepository } from '../users/users.repository';
import { OwnershipTransaction } from '../devices/ownership.repository';
import { Owner, Profile, Scope } from './ai.dto';
export declare class AiProvidersRepository {
    private readonly pool;
    constructor(pool: Pool);
    transaction<T>(work: (tx: AITransaction) => Promise<T>): Promise<T>;
}
export interface Provider {
    id: string;
    code: string;
    name: string;
    isEnabled: number;
}
export interface Model {
    id: string;
    providerId: string;
    modelCode: string;
    capability: string;
    isEnabled: number;
}
export interface Credential {
    id: string;
    providerId: string;
    label: string;
    secretHint: string | null;
    isActive: number;
    secretCiphertext?: string;
}
export declare class AITransaction {
    private readonly pool;
    private readonly connection;
    readonly users: UsersRepository;
    readonly ownership: OwnershipTransaction;
    constructor(pool: Pool, connection: PoolConnection);
    requireApprovedRobot(userId: string): Promise<void>;
    rows<T>(sql: string, values?: unknown[]): Promise<T[]>;
    provider(id: string): Promise<Provider>;
    providers(): Promise<Provider[]>;
    model(id: string): Promise<Model>;
    models(providerId: string): Promise<Model[]>;
    profile(userId: string): Promise<Profile>;
    setting(key: string): Promise<unknown>;
    scope(userId: string): Promise<Scope>;
    activeCredential(owner: Owner, providerId: string): Promise<Credential>;
    credentials(owner: Owner): Promise<Credential[]>;
    credential(owner: Owner, id: string): Promise<Credential>;
    saveProfile(userId: string, p: Profile): Promise<void>;
    saveSetting(key: string, value: unknown, actor: string): Promise<void>;
    updateProvider(id: string, enabled: boolean): Promise<void>;
    insertCredential(owner: Owner, providerId: string, label: string, ciphertext: string): Promise<string>;
    replaceCredential(owner: Owner, id: string, label: string, ciphertext: string): Promise<void>;
    revokeCredential(owner: Owner, id: string): Promise<void>;
    audit(actor: string | null, action: string, entityId: string | null, metadata: unknown): Promise<void>;
}
