import { ForbiddenException, Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createHmac, timingSafeEqual } from 'node:crypto';
import { MemoryUpdateConfirmationBinding, MemoryUpdateConfirmationVerifier } from './memory-update-confirmation';

/** HMAC verifier shared with trusted voice mutation infrastructure. */
@Injectable()
export class MemoryConfirmationService implements MemoryUpdateConfirmationVerifier {
  private readonly consumed = new Set<string>();
  constructor(private readonly config: ConfigService) {}
  async verifyAndConsume(proof: string, binding: MemoryUpdateConfirmationBinding): Promise<boolean> {
    const secret = this.config.get<string>('toolExecution.voiceMutationSecret');
    if (!secret) return false;
    if (binding.expiresAt && (!Number.isFinite(Date.parse(binding.expiresAt)) ||
        Date.parse(binding.expiresAt) <= Date.now() || Date.parse(binding.expiresAt) > Date.now() + 300_000)) return false;
    const payload = JSON.stringify(binding, Object.keys(binding).sort());
    const expected = createHmac('sha256', secret).update(payload).digest('base64url');
    if (!/^[A-Za-z0-9_-]{43,128}$/.test(proof) || proof.length !== expected.length) return false;
    const valid = timingSafeEqual(Buffer.from(proof), Buffer.from(expected));
    if (!valid || this.consumed.has(proof)) return false;
    this.consumed.add(proof);
    return true;
  }
}
