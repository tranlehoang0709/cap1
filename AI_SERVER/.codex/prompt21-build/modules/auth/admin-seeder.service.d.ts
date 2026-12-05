import { OnApplicationBootstrap } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Pool } from 'mysql2/promise';
export declare class AdminSeeder implements OnApplicationBootstrap {
    private readonly pool;
    private readonly config;
    constructor(pool: Pool, config: ConfigService);
    onApplicationBootstrap(): Promise<void>;
}
