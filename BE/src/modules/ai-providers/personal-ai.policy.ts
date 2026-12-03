export function historyAllowed(row?: {save: number | boolean}): boolean {
  return row === undefined || row.save === 1 || row.save === true;
}
export function validRequestId(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Za-z0-9_-]{16,128}$/.test(value);
}
