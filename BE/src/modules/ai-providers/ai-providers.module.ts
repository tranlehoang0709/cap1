import { Module } from '@nestjs/common';
import { DatabaseModule } from '../../database/database.module';
import { AiProvidersRepository } from './ai-providers.repository';
import { AiProvidersService } from './ai-providers.service';
import { SecretEncryptionService } from '../api-keys/secret-encryption.service';
import { InternalAIConfigGuard } from './ai.guards';
import { AiProfilesController, InternalAIConfigController } from '../ai-profiles/ai-profiles.controller';
import { UsersModule } from '../users/users.module';
import { UserPairingGuard } from '../pairing/user-pairing.guard';
import { DevicesModule } from '../devices/devices.module';
import { PersonalAIService } from './personal-ai.service';
import { PersonalAIController } from './personal-ai.controller';
import { PersonalAssistantModule } from '../personal-assistant/personal-assistant.module';

@Module({imports:[DatabaseModule,UsersModule,DevicesModule,PersonalAssistantModule],controllers:[InternalAIConfigController,AiProfilesController,PersonalAIController],
  providers:[AiProvidersRepository,AiProvidersService,SecretEncryptionService,InternalAIConfigGuard,UserPairingGuard,PersonalAIService],
  exports:[AiProvidersService]})
export class AiProvidersModule {}
