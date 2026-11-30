type EventRow = {
  id: string; starts_at: Date | string; ends_at?: Date | string | null; timezone?: string;
  status?: string; deleted_at?: unknown; recurrence_rule?: unknown; series_id?: string;
  recurrence_index?: number; recurrence_exception?: boolean | number;
  recurrence_exceptions?: unknown;
};

const DAY = 86_400_000;

function wallTime(zone: Intl.DateTimeFormat, instant: number) {
  const parts = Object.fromEntries(zone.formatToParts(instant).map(part => [part.type, Number(part.value)]));
  const value = new Date(0);
  value.setUTCFullYear(parts.year, parts.month - 1, parts.day);
  value.setUTCHours(parts.hour, parts.minute, parts.second, ((instant % 1000) + 1000) % 1000);
  return value.getTime();
}

function instantAt(zone: Intl.DateTimeFormat, wall: number, guess: number) {
  for (let attempt = 0; attempt < 4; attempt++) {
    const delta = wall - wallTime(zone, guess);
    if (!delta) return guess;
    guess += delta;
  }
  throw new Error('Unresolved local recurrence time');
}

function parseRule(value: unknown) {
  if (typeof value !== 'string') throw new Error('Unsupported recurrence encoding');
  const parts = new Map<string, string>();
  for (const token of value.replace(/^RRULE:/, '').split(';')) {
    const [key, setting, ...extra] = token.split('=');
    if (extra.length || !setting || parts.has(key) || !['FREQ', 'INTERVAL', 'COUNT', 'UNTIL'].includes(key)) {
      throw new Error('Unsupported recurrence option');
    }
    parts.set(key, setting);
  }
  const freq = parts.get('FREQ');
  if (freq !== 'DAILY' && freq !== 'WEEKLY') throw new Error('Unsupported recurrence frequency');
  const number = (key: string, fallback: number) => {
    const raw = parts.get(key);
    if (raw === undefined) return fallback;
    if (!/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw)) || Number(raw) < 1) {
      throw new Error('Invalid recurrence integer');
    }
    return Number(raw);
  };
  let until = Infinity;
  const rawUntil = parts.get('UNTIL');
  if (rawUntil) {
    const match = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z$/.exec(rawUntil);
    if (!match || parts.has('COUNT')) throw new Error('Invalid recurrence limit');
    const iso = `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}.000Z`;
    const value = new Date(iso);
    if (!Number.isFinite(value.getTime()) || value.toISOString() !== iso) throw new Error('Invalid recurrence date');
    until = value.getTime();
  }
  return { spacing: number('INTERVAL', 1) * (freq === 'WEEKLY' ? 7 : 1) * DAY,
    count: number('COUNT', Infinity), until };
}

export function planningOccurrences(rows: EventRow[], from: Date, to: Date) {
  const blockers = new Set<string>();
  const occurrences: { key: string; starts_at: string; ends_at: string }[] = [];
  const replacements = new Map<string, Set<number>>();
  for (const row of rows) {
    if (!row.recurrence_exception) continue;
    if (!row.series_id || !Number.isSafeInteger(row.recurrence_index)) {
      blockers.add('calendar_occurrences_and_exceptions');
      continue;
    }
    const indexes = replacements.get(row.series_id) ?? new Set<number>();
    indexes.add(row.recurrence_index!);
    replacements.set(row.series_id, indexes);
  }
  const append = (key: string, left: number, right: number) => {
    if (left < to.getTime() && right > from.getTime()) {
      occurrences.push({ key, starts_at: new Date(left).toISOString(), ends_at: new Date(right).toISOString() });
    }
  };
  for (const row of rows) {
    if (row.deleted_at || ['cancelled', 'canceled'].includes(row.status ?? '')) continue;
    if (row.recurrence_exceptions != null &&
        (typeof row.recurrence_exceptions !== 'object' || Object.keys(row.recurrence_exceptions).length > 0)) {
      blockers.add('calendar_occurrences_and_exceptions');
      continue;
    }
    const start = new Date(row.starts_at).getTime();
    const end = row.ends_at ? new Date(row.ends_at).getTime() : NaN;
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) {
      if (row.recurrence_rule || !Number.isFinite(start) || (start >= from.getTime() && start < to.getTime())) {
        blockers.add('calendar_event_end_time');
      }
      continue;
    }
    if (!row.recurrence_rule || row.recurrence_exception) {
      append(row.id, start, end);
      continue;
    }
    try {
      const rule = parseRule(row.recurrence_rule);
      const removed = replacements.get(row.series_id ?? '');
      if ((removed && !Number.isSafeInteger(row.recurrence_index)) || !row.timezone) {
        throw new Error('Missing series metadata');
      }
      const zone = new Intl.DateTimeFormat('en-US', { timeZone: row.timezone, hourCycle: 'h23',
        year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' });
      const wallStart = wallTime(zone, start);
      const duration = end - start;
      // Start at the first candidate wall-clock instance that may overlap.
      const first = Math.max(0, Math.floor((wallTime(zone, from.getTime() - duration) - wallStart) / rule.spacing));
      for (let index = first; index < rule.count; index++) {
        const guess = start + index * rule.spacing;
        if (guess >= to.getTime() + 2 * DAY) break;
        const left = instantAt(zone, wallStart + index * rule.spacing, guess);
        if (left >= to.getTime() || left > rule.until) break;
        if (!removed?.has(row.recurrence_index! + index)) append(`${row.id}:${index}`, left, left + duration);
      }
    } catch {
      blockers.add('calendar_occurrences_and_exceptions');
    }
  }
  return { occurrences, blockers: [...blockers] };
}
