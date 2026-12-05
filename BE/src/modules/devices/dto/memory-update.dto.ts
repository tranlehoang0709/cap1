import { BadRequestException } from '@nestjs/common';
import { deviceId } from './device-query.dto';
import { authorizationInput } from './ownership.dto';

const memoryType = /^(?:profile\.(?:name|residence)|(?:preference|habit)\.item\.[0-9a-f]{16})$/;
const fields = new Set(['deviceUid', 'credential', 'expectedOwner', 'memory_id',
  'expected_memory_type', 'expected_content', 'new_content', 'confirmation_proof', 'expected_updated_at', 'expires_at']);

export interface MemoryUpdateInput {
  deviceUid: string;
  credential: string;
  expectedOwner: string;
  memory_id: string;
  expected_memory_type: string;
  expected_content: string;
  new_content: string;
  confirmation_proof: string;
  expected_updated_at?: string;
  expires_at?: string;
}

export interface MemoryDeleteInput {
  deviceUid: string; credential: string; expectedOwner: string;
  memory_id: string; expected_memory_type: string; expected_content: string;
  confirmation_proof: string;
  expected_updated_at?: string;
  expires_at?: string;
}

export function memoryDeleteInput(body: unknown): MemoryDeleteInput {
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new BadRequestException('INVALID_INPUT');
  const input = body as Record<string, unknown>;
  for (const key of ['expected_updated_at','expires_at']) if (input[key] !== undefined && (typeof input[key] !== 'string' || !Number.isFinite(Date.parse(input[key] as string)))) throw new BadRequestException('INVALID_MEMORY_SNAPSHOT');
  const allowed = new Set(['deviceUid','credential','expectedOwner','memory_id','expected_memory_type','expected_content','confirmation_proof','expected_updated_at','expires_at']);
  if (Object.keys(input).some(k => !allowed.has(k)) ||
      typeof input.deviceUid !== 'string' || typeof input.credential !== 'string' ||
      typeof input.expectedOwner !== 'string' || typeof input.expected_content !== 'string' ||
      typeof input.expected_memory_type !== 'string' || typeof input.confirmation_proof !== 'string') {
    throw new BadRequestException('INVALID_INPUT');
  }
  const memoryId = deviceId(input.memory_id);
  if (!/^(?:profile\.(?:name|residence)|(?:preference|habit)\.item\.[0-9a-f]{16})$/.test(input.expected_memory_type) ||
      !input.expected_content.trim() || input.expected_content.length > 4000 ||
      !/^[A-Za-z0-9_.-]{32,512}$/.test(input.confirmation_proof)) throw new BadRequestException('INVALID_INPUT');
  return {deviceUid: input.deviceUid, credential: input.credential, expectedOwner: input.expectedOwner,
    memory_id: memoryId, expected_memory_type: input.expected_memory_type,
    expected_content: input.expected_content, confirmation_proof: input.confirmation_proof,
    ...(input.expected_updated_at ? {expected_updated_at: input.expected_updated_at as string} : {}),
    ...(input.expires_at ? {expires_at: input.expires_at as string} : {})};
}

export function memoryUpdateInput(body: unknown): MemoryUpdateInput {
  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    throw new BadRequestException('INVALID_MEMORY_UPDATE');
  }
  const input = body as Record<string, unknown>;
  for (const key of ['expected_updated_at','expires_at']) if (input[key] !== undefined && (typeof input[key] !== 'string' || !Number.isFinite(Date.parse(input[key] as string)))) throw new BadRequestException('INVALID_MEMORY_SNAPSHOT');
  if (Object.keys(input).some(key => !fields.has(key)) ||
      typeof input.expected_memory_type !== 'string' || !memoryType.test(input.expected_memory_type) ||
      typeof input.expected_content !== 'string' || !input.expected_content.trim() ||
      input.expected_content.length > 65_535 ||
      typeof input.new_content !== 'string' || !input.new_content.trim() ||
      [...input.new_content].length > 120 || /[\p{Cc}\p{Cf}\p{Cs}]/u.test(input.new_content)) {
    throw new BadRequestException('INVALID_MEMORY_UPDATE');
  }
  if (typeof input.confirmation_proof !== 'string' ||
      !/^[A-Za-z0-9_.-]{32,512}$/.test(input.confirmation_proof)) {
    throw new BadRequestException('MEMORY_CONFIRMATION_REQUIRED');
  }
  return {
    ...authorizationInput({ deviceUid: input.deviceUid, credential: input.credential }),
    expectedOwner: deviceId(input.expectedOwner),
    memory_id: deviceId(input.memory_id),
    expected_memory_type: input.expected_memory_type,
    expected_content: input.expected_content,
    new_content: input.new_content,
    confirmation_proof: input.confirmation_proof,
    ...(input.expected_updated_at ? {expected_updated_at: input.expected_updated_at as string} : {}),
    ...(input.expires_at ? {expires_at: input.expires_at as string} : {}),
  };
}
