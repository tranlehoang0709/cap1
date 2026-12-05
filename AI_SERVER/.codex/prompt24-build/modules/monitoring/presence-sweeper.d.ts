import { OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { MonitoringRepository } from './monitoring.repository';
export declare class PresenceSweeper implements OnApplicationBootstrap, OnApplicationShutdown {
    private readonly monitoring;
    private readonly config;
    private timer?;
    private running;
    private readonly logger;
    constructor(monitoring: MonitoringRepository, config: ConfigService);
    onApplicationBootstrap(): void;
    onApplicationShutdown(): Promise<void>;
}
