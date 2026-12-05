export const MEMORY_UPDATE_CONFIRMATION_VERIFIER = Symbol('MEMORY_UPDATE_CONFIRMATION_VERIFIER');

export interface MemoryUpdateConfirmationBinding {
  readonly operation: 'memory.update' | 'memory.delete';
  readonly ownerId: string;
  readonly deviceId: string;
  readonly memoryId: string;
  readonly expectedType: string;
  readonly expectedContent: string;
  readonly newType?: string;
  readonly newContent?: string;
  readonly expectedUpdatedAt?: string;
  readonly expiresAt?: string;
}

export interface MemoryUpdateConfirmationVerifier {
  /** Verify an unexpired independently issued proof of this exact binding and prevent reuse. */
  verifyAndConsume(proof: string, binding: MemoryUpdateConfirmationBinding): Promise<boolean>;
}
