import { historyAllowed, validRequestId } from '../src/modules/ai-providers/personal-ai.policy';

describe('Personal AI durable history policy', () => {
  it('defaults missing privacy on but respects explicit off', () => {
    expect(historyAllowed(undefined)).toBe(true);
    expect(historyAllowed({save: 0})).toBe(false);
    expect(historyAllowed({save: 1})).toBe(true);
  });
  it('requires stable bounded request IDs, never message-content deduplication', () => {
    expect(validRequestId('a'.repeat(32))).toBe(true);
    expect(validRequestId('same text')).toBe(false);
    expect(validRequestId('x'.repeat(129))).toBe(false);
  });
});
