import { OnModuleDestroy, OnModuleInit } from '@nestjs/common';
import { PersonalAssistantRepository } from './personal-assistant.repository';
export declare class ReminderSchedulerService implements OnModuleInit, OnModuleDestroy {
    private readonly repo;
    private readonly logger;
    private timer;
    private running;
    constructor(repo: PersonalAssistantRepository);
    onModuleInit(): void;
    onModuleDestroy(): void;
    tick(limit?: number): Promise<{
        processed: number;
        delivered: number;
        retried: number;
    }>;
}
