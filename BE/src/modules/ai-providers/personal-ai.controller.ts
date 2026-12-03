import { Body, Controller, Post, UseGuards } from '@nestjs/common';
import { Public } from '../../common/decorators/public.decorator';
import { InternalDeviceGuard } from '../devices/internal-device.guard';
import { PersonalAIService } from './personal-ai.service';

@Controller('internal/personal-ai')
@Public()
@UseGuards(InternalDeviceGuard)
export class PersonalAIController {
  constructor(private readonly service: PersonalAIService) {}
  @Post('context') context(@Body() body: unknown) { return this.service.execute('context', body); }
  @Post('query') query(@Body() body: unknown) { return this.service.execute('query', body); }
  @Post('turn') turn(@Body() body: unknown) { return this.service.execute('turn', body); }
  @Post('remember') remember(@Body() body: unknown) { return this.service.execute('remember', body); }
  @Post('memory-change') memoryChange(@Body() body: unknown) { return this.service.execute('memory-change', body); }
}
