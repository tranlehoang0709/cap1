import { Module } from '@nestjs/common';
import { DatabaseModule } from '../../database/database.module';
import { DevicesController } from './devices.controller';
import { DevicesRepository } from './devices.repository';
import { DevicesService } from './devices.service';
import { ConfigModule } from '@nestjs/config';
import { UsersModule } from '../users/users.module';
import { UserDevicesController, DashboardAccessController, InternalDevicesController,
  InternalMemoryUpdateController } from './ownership.controller';
import { OwnershipRepository } from './ownership.repository';
import { OwnershipService } from './ownership.service';
import { UserPairingGuard } from '../pairing/user-pairing.guard';
import { PairingModule } from '../pairing/pairing.module';
import { InternalDeviceGuard } from './internal-device.guard';
import { MEMORY_UPDATE_CONFIRMATION_VERIFIER } from './memory-update-confirmation';
import { MemoryConfirmationService } from './memory-confirmation.service';

@Module({ imports: [DatabaseModule, ConfigModule, UsersModule, PairingModule], controllers: [DevicesController, UserDevicesController, DashboardAccessController, InternalDevicesController, InternalMemoryUpdateController], providers: [DevicesRepository, DevicesService, OwnershipRepository, OwnershipService, UserPairingGuard, InternalDeviceGuard, MemoryConfirmationService, { provide: MEMORY_UPDATE_CONFIRMATION_VERIFIER, useExisting: MemoryConfirmationService }], exports: [DevicesService] })
export class DevicesModule {}
