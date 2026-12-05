import { OnApplicationShutdown } from '@nestjs/common';
import { Pool } from 'mysql2/promise';
export declare class DatabaseService implements OnApplicationShutdown {
    private readonly pool;
    constructor(pool: Pool);
    getPool(): Pool;
    onApplicationShutdown(): Promise<void>;
}
