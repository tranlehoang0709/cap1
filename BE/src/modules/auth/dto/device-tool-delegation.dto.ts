import { IsIn, IsOptional, IsString, MaxLength, MinLength } from 'class-validator';

export class DeviceToolDelegationDto {
  @IsString() @MinLength(1) @MaxLength(128)
  device_uid!: string;
  @IsString() @MinLength(43) @MaxLength(128)
  credential!: string;
  @IsString() @MinLength(1) @MaxLength(128)
  session_id!: string;
  @IsString() @MinLength(16) @MaxLength(128)
  proof_nonce!: string;
  @IsIn(['schedule.query', 'event.query', 'event.check_conflict', 'event.create', 'event.update', 'event.delete', 'planning.commit', 'task.query', 'task.create', 'task.update', 'reminder.query', 'reminder.create', 'reminder.update', 'reminder.delete', 'reminder.delivery'])
  scope!: 'schedule.query' | 'event.query' | 'event.check_conflict' | 'event.create' | 'event.update' | 'event.delete' | 'planning.commit' | 'task.query' | 'task.create' | 'task.update' | 'reminder.query' | 'reminder.create' | 'reminder.update' | 'reminder.delete' | 'reminder.delivery';
  @IsOptional() @IsString() @MinLength(1) @MaxLength(128)
  expected_owner?: string;
}
