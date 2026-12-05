import { Injectable, Logger, OnModuleDestroy, OnModuleInit } from '@nestjs/common';
import { PersonalAssistantRepository } from './personal-assistant.repository';

@Injectable()
export class ReminderSchedulerService implements OnModuleInit, OnModuleDestroy {
  private readonly logger = new Logger(ReminderSchedulerService.name);
  private timer: NodeJS.Timeout | null = null;
  private running = false;

  constructor(private readonly repo: PersonalAssistantRepository) {}

  onModuleInit(): void {
    if (process.env.NODE_ENV === 'test' || process.env.REMINDER_SCHEDULER_DISABLED === 'true') {
      return;
    }
    this.timer = setInterval(() => {
      void this.tick();
    }, 30_000);
    this.timer.unref();
    // Run an initial sweep shortly after startup so overdue reminders after restart are processed.
    const initial = setTimeout(() => {
      void this.tick();
    }, 2_000);
    initial.unref();
  }

  onModuleDestroy(): void {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  async tick(limit = 50): Promise<{ processed: number; delivered: number; retried: number }> {
    if (this.running) {
      return { processed: 0, delivered: 0, retried: 0 };
    }
    this.running = true;
    try {
      return await this.repo.processDueWebReminders(limit);
    } catch (error) {
      this.logger.warn(
        `Reminder scheduler tick failed: ${error instanceof Error ? error.message : String(error)}`
      );
      return { processed: 0, delivered: 0, retried: 0 };
    } finally {
      this.running = false;
    }
  }
}
