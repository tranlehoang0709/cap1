import { CanActivate, ExecutionContext } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { DevicesService } from '../../modules/devices/devices.service';
export declare class DeviceAuthGuard implements CanActivate {
    private readonly reflector;
    private readonly devices;
    constructor(reflector: Reflector, devices: DevicesService);
    canActivate(context: ExecutionContext): Promise<boolean>;
}
