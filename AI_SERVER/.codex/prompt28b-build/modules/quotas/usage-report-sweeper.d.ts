import { OnApplicationBootstrap, OnApplicationShutdown } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { QuotasService } from './quotas.service';
export declare class UsageReportSweeper implements OnApplicationBootstrap, OnApplicationShutdown {
    private readonly quotas;
    private readonly config;
    private timer?;
    private running;
    private readonly logger;
    constructor(quotas: QuotasService, config: ConfigService);
    onApplicationBootstrap(): void;
    onApplicationShutdown(): Promise<void>;
}
