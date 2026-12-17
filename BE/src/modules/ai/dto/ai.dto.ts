import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Type } from 'class-transformer';
import { IsBoolean, IsIn, IsInt, IsOptional, IsString, Matches, Max, MaxLength, Min, MinLength } from 'class-validator';
export class NovaPreviewDto {
  @IsString() @Matches(/^[1-9][0-9]{0,18}$/) device_id!:string;
  @IsIn(['wave','thinking','success']) pose!:'wave'|'thinking'|'success';
}
export class ProviderDto {@ApiProperty() @IsBoolean() is_enabled!:boolean;@ApiPropertyOptional() @IsOptional() @IsString() @MaxLength(24) health_status?:string}
export class ProfileDto {@ApiPropertyOptional() @IsOptional() @IsString() @MaxLength(100) assistant_name?:string;@ApiPropertyOptional() @IsOptional() @IsString() @MaxLength(8000) system_prompt?:string;@ApiPropertyOptional() @IsOptional() @IsString() @MaxLength(20) language_code?:string;@ApiPropertyOptional() @IsOptional() @IsString() @MaxLength(100) voice_code?:string;@ApiPropertyOptional() @IsOptional() @IsString() preferred_provider_id?:string;@ApiPropertyOptional() @IsOptional() @IsString() preferred_llm_model_id?:string}
export class KeyDto {@ApiProperty() @IsString() @MaxLength(100) label!:string;@ApiProperty() @IsString() @MinLength(8) @MaxLength(4096) secret!:string;@ApiProperty() @IsString() provider_id!:string}
export class ReplaceKeyDto {@ApiProperty() @IsString() @MaxLength(100) label!:string;@ApiProperty() @IsString() @MinLength(8) @MaxLength(4096) secret!:string}
export class ModelDto {@ApiProperty() @IsString() provider_id!:string;@ApiProperty() @IsString() @Matches(/^[A-Za-z0-9][A-Za-z0-9._:\/-]{0,119}$/) model_code!:string;@ApiProperty() @IsIn(['llm','stt','tts']) capability!:'llm'|'stt'|'tts';@ApiPropertyOptional({default:true}) @IsOptional() @IsBoolean() is_enabled=true}
export class ModelPatchDto {@ApiPropertyOptional() @IsOptional() @IsString() @Matches(/^[A-Za-z0-9][A-Za-z0-9._:\/-]{0,119}$/) model_code?:string;@ApiPropertyOptional() @IsOptional() @IsBoolean() is_enabled?:boolean}
export class ChatDto {@ApiProperty() @IsString() @MinLength(1) @MaxLength(16000) content!:string;@ApiPropertyOptional() @IsOptional() @IsString() @Matches(/^[1-9][0-9]{0,18}$/) provider_id?:string;@ApiPropertyOptional() @IsOptional() @IsString() @Matches(/^[1-9][0-9]{0,18}$/) conversation_id?:string;@ApiPropertyOptional() @IsOptional() @IsString() @Matches(/^[a-zA-Z0-9_-]{16,80}$/) request_id?:string}
export class PageDto {@ApiPropertyOptional({default:1}) @IsOptional() @Type(()=>Number) @IsInt() @Min(1) page=1;@ApiPropertyOptional({default:20}) @IsOptional() @Type(()=>Number) @IsInt() @Min(1) @Max(100) limit=20}
export class QuotaDto {@ApiPropertyOptional() @IsOptional() @IsString() user_id?:string;@ApiPropertyOptional() @IsOptional() @IsString() provider_id?:string;@ApiPropertyOptional() @IsOptional() @Type(()=>Number) @IsInt() @Min(1) requests_per_minute?:number;@ApiPropertyOptional() @IsOptional() @Type(()=>Number) @IsInt() @Min(1) requests_per_day?:number;@ApiPropertyOptional() @IsOptional() @IsString() tokens_per_month?:string}
