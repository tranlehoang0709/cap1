import { Module } from '@nestjs/common';
import { DatabaseModule } from '../../database/database.module';
import { SecretCipherService } from '../../common/crypto/secret-cipher.service';
import { AiController } from './ai.controller';
import { AiRepository } from './ai.repository';
import { AiService } from './ai.service';
import { AuthModule } from '../auth/auth.module';
import { AiProvidersModule } from '../ai-providers/ai-providers.module';
@Module({imports:[DatabaseModule,AuthModule,AiProvidersModule],controllers:[AiController],providers:[AiRepository,AiService,SecretCipherService],exports:[AiService]}) export class AiModule {}
