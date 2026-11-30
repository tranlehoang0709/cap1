export type RecurrenceFreq = 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY';
export type WeekdayCode = 'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU';

export interface RecurrenceRule {
  freq: RecurrenceFreq;
  interval: number;
  byweekday?: WeekdayCode[];
  until?: string | null;
  count?: number | null;
  timezone?: string;
}

export interface EventSeriesRow {
  id: string;
  user_id: string;
  plan_id: string | null;
  plan_title: string | null;
  title: string;
  description: string | null;
  location: string | null;
  start_at: string;
  end_at: string | null;
  status: 'scheduled' | 'completed' | 'cancelled';
  timezone: string;
  series_id: string | null;
  recurrence_rule: RecurrenceRule | null;
  recurrence_index: number | null;
  recurrence_exception: boolean;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExpandedEventOccurrence extends EventSeriesRow {
  occurrence_id: string;
  is_recurring: boolean;
  occurrence_start_at: string;
  occurrence_end_at: string | null;
}

const WEEKDAY_ORDER: WeekdayCode[] = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
const DAY_MS = 86_400_000;
const MAX_EXPANSION_ITERATIONS = 2000;

export function normalizeTimezone(tz?: string | null): string {
  const candidate = (tz ?? '').trim() || 'Asia/Ho_Chi_Minh';
  try {
    Intl.DateTimeFormat('en-US', { timeZone: candidate });
    return candidate;
  } catch {
    return 'Asia/Ho_Chi_Minh';
  }
}

export function parseRecurrenceRule(raw: unknown): RecurrenceRule | null {
  if (raw === null || raw === undefined || raw === '') return null;
  let obj: Record<string, unknown> | null = null;
  if (typeof raw === 'string') {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    if (trimmed.startsWith('{')) {
      try {
        obj = JSON.parse(trimmed) as Record<string, unknown>;
      } catch {
        return null;
      }
    } else {
      const parts = new Map<string, string>();
      for (const token of trimmed.replace(/^RRULE:/i, '').split(';')) {
        const [k, v] = token.split('=');
        if (k && v) parts.set(k.toUpperCase(), v.toUpperCase());
      }
      const freq = parts.get('FREQ');
      if (!freq || !['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(freq)) return null;
      const interval = Math.max(1, Number(parts.get('INTERVAL') ?? 1) || 1);
      const countRaw = parts.get('COUNT');
      const count = countRaw ? Math.max(1, Number(countRaw) || 1) : null;
      const byday = parts.get('BYDAY')?.split(',').filter((d): d is WeekdayCode =>
        WEEKDAY_ORDER.includes(d as WeekdayCode)
      );
      const untilRaw = parts.get('UNTIL');
      let until: string | null = null;
      if (untilRaw) {
        const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})Z?)?$/.exec(untilRaw);
        if (m) {
          until = `${m[1]}-${m[2]}-${m[3]}T${m[4] ?? '23'}:${m[5] ?? '59'}:${m[6] ?? '59'}.000Z`;
        }
      }
      return {
        freq: freq as RecurrenceFreq,
        interval,
        ...(byday && byday.length > 0 ? { byweekday: byday } : {}),
        ...(until ? { until } : {}),
        ...(count ? { count } : {}),
      };
    }
  } else if (typeof raw === 'object') {
    obj = raw as Record<string, unknown>;
  }
  if (!obj) return null;
  const freq = String(obj.freq ?? '').toUpperCase();
  if (!['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(freq)) return null;
  const interval = Math.max(1, Math.min(365, Math.floor(Number(obj.interval ?? 1) || 1)));
  const byweekday = Array.isArray(obj.byweekday)
    ? Array.from(
        new Set(
          obj.byweekday
            .map((d) => String(d).toUpperCase())
            .filter((d): d is WeekdayCode => WEEKDAY_ORDER.includes(d as WeekdayCode))
        )
      )
    : undefined;
  const count =
    obj.count !== null && obj.count !== undefined && Number(obj.count) >= 1
      ? Math.min(500, Math.floor(Number(obj.count)))
      : null;
  let until: string | null = null;
  if (typeof obj.until === 'string' && obj.until.trim()) {
    const d = new Date(obj.until.trim());
    if (!Number.isNaN(d.getTime())) until = d.toISOString();
  }
  return {
    freq: freq as RecurrenceFreq,
    interval,
    ...(byweekday && byweekday.length > 0 ? { byweekday } : {}),
    ...(until ? { until } : {}),
    ...(count ? { count } : {}),
    ...(typeof obj.timezone === 'string' && obj.timezone.trim()
      ? { timezone: normalizeTimezone(obj.timezone) }
      : {}),
  };
}

interface LocalDateParts {
  year: number;
  month: number; // 1..12
  day: number; // 1..31
  hour: number;
  minute: number;
  second: number;
}

function getLocalParts(instantMs: number, timeZone: string): LocalDateParts {
  const fmt = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
  const map = Object.fromEntries(
    fmt.formatToParts(instantMs).map((p) => [p.type, Number(p.value)])
  );
  return {
    year: map.year,
    month: map.month,
    day: map.day,
    hour: map.hour === 24 ? 0 : map.hour,
    minute: map.minute,
    second: map.second,
  };
}

function daysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function localPartsToUtcMs(parts: LocalDateParts, timeZone: string): number {
  const targetWall = Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second,
    0
  );
  let guess = targetWall;
  for (let i = 0; i < 4; i++) {
    const actual = getLocalParts(guess, timeZone);
    const actualWall = Date.UTC(
      actual.year,
      actual.month - 1,
      actual.day,
      actual.hour,
      actual.minute,
      actual.second,
      0
    );
    const delta = targetWall - actualWall;
    if (delta === 0) return guess;
    guess += delta;
  }
  return guess;
}

function weekdayIndexMondayStart(year: number, month: number, day: number): number {
  const jsDay = new Date(Date.UTC(year, month - 1, day)).getUTCDay(); // 0=Sun..6=Sat
  return (jsDay + 6) % 7; // 0=MO..6=SU
}

function addDaysLocal(parts: LocalDateParts, deltaDays: number): LocalDateParts {
  const d = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + deltaDays));
  return {
    ...parts,
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
  };
}

export function generateOccurrenceStartMs(
  masterStartMs: number,
  rule: RecurrenceRule,
  rangeEndMs: number,
  fallbackTimezone = 'Asia/Ho_Chi_Minh'
): Array<{ index: number; startMs: number }> {
  const tz = normalizeTimezone(rule.timezone ?? fallbackTimezone);
  const startParts = getLocalParts(masterStartMs, tz);
  const untilMs = rule.until ? new Date(rule.until).getTime() : Infinity;
  const maxCount = rule.count ?? Infinity;
  const hardEndMs = Math.min(rangeEndMs, untilMs);

  const results: Array<{ index: number; startMs: number }> = [];
  if (masterStartMs > hardEndMs && maxCount <= 0) return results;

  if (rule.freq === 'DAILY') {
    for (let idx = 0; idx < MAX_EXPANSION_ITERATIONS; idx++) {
      if (idx >= maxCount) break;
      const p = addDaysLocal(startParts, idx * rule.interval);
      const ms = localPartsToUtcMs(p, tz);
      if (ms > hardEndMs) break;
      results.push({ index: idx, startMs: ms });
    }
    return results;
  }

  if (rule.freq === 'WEEKLY') {
    const startWd = weekdayIndexMondayStart(startParts.year, startParts.month, startParts.day);
    const selectedDays =
      rule.byweekday && rule.byweekday.length > 0
        ? rule.byweekday.map((w) => WEEKDAY_ORDER.indexOf(w)).sort((a, b) => a - b)
        : [startWd];
    const weekStartParts = addDaysLocal(startParts, -startWd);
    let idx = 0;
    for (let week = 0; week < MAX_EXPANSION_ITERATIONS; week += rule.interval) {
      for (const wd of selectedDays) {
        const candidateParts = addDaysLocal(weekStartParts, week * 7 + wd);
        const ms = localPartsToUtcMs(candidateParts, tz);
        if (ms < masterStartMs) continue;
        if (ms > hardEndMs || idx >= maxCount) return results;
        results.push({ index: idx, startMs: ms });
        idx++;
      }
      if (week * 7 * DAY_MS + masterStartMs > hardEndMs + 14 * DAY_MS) break;
    }
    return results;
  }

  if (rule.freq === 'MONTHLY') {
    let idx = 0;
    for (let step = 0; step < MAX_EXPANSION_ITERATIONS; step++) {
      if (idx >= maxCount) break;
      const totalMonths = startParts.year * 12 + (startParts.month - 1) + step * rule.interval;
      const year = Math.floor(totalMonths / 12);
      const month = (totalMonths % 12) + 1;
      // RFC 5545 Section 3.3.10: invalid dates (e.g. Feb 30/31, Apr 31) MUST be skipped and not counted.
      if (startParts.day > daysInMonth(year, month)) continue;
      const ms = localPartsToUtcMs({ ...startParts, year, month, day: startParts.day }, tz);
      if (ms > hardEndMs) break;
      results.push({ index: idx, startMs: ms });
      idx++;
    }
    return results;
  }

  // YEARLY (RFC 5545: Feb 29 only occurs in leap years; non-leap years are skipped and not counted)
  let idx = 0;
  for (let step = 0; step < MAX_EXPANSION_ITERATIONS; step++) {
    if (idx >= maxCount) break;
    const year = startParts.year + step * rule.interval;
    const month = startParts.month;
    if (startParts.day > daysInMonth(year, month)) continue;
    const ms = localPartsToUtcMs({ ...startParts, year, month, day: startParts.day }, tz);
    if (ms > hardEndMs) break;
    results.push({ index: idx, startMs: ms });
    idx++;
  }
  return results;
}

export function expandRecurringEvents(
  rows: EventSeriesRow[],
  from: Date,
  to: Date
): ExpandedEventOccurrence[] {
  const fromMs = from.getTime();
  const toMs = to.getTime();

  // Map exceptions by series_id -> Set<recurrence_index>
  const exceptionMap = new Map<string, Map<number, EventSeriesRow>>();
  for (const row of rows) {
    if (row.recurrence_exception && row.series_id && row.recurrence_index !== null) {
      let byIdx = exceptionMap.get(row.series_id);
      if (!byIdx) {
        byIdx = new Map();
        exceptionMap.set(row.series_id, byIdx);
      }
      byIdx.set(row.recurrence_index, row);
    }
  }

  const expanded: ExpandedEventOccurrence[] = [];

  for (const row of rows) {
    if (row.deleted_at) continue;

    // Exception rows or standalone non-recurring events
    if (row.recurrence_exception || !row.recurrence_rule) {
      const startMs = new Date(row.start_at).getTime();
      const endMs = row.end_at ? new Date(row.end_at).getTime() : startMs;
      if (endMs >= fromMs && startMs <= toMs) {
        expanded.push({
          ...row,
          occurrence_id: row.id,
          is_recurring: Boolean(row.series_id),
          occurrence_start_at: row.start_at,
          occurrence_end_at: row.end_at,
        });
      }
      continue;
    }

    const masterStartMs = new Date(row.start_at).getTime();
    const durationMs = row.end_at ? Math.max(0, new Date(row.end_at).getTime() - masterStartMs) : 0;
    const seriesExceptions = row.series_id ? exceptionMap.get(row.series_id) : undefined;
    const starts = generateOccurrenceStartMs(masterStartMs, row.recurrence_rule, toMs, row.timezone);

    for (const { index, startMs } of starts) {
      if (seriesExceptions?.has(index)) {
        // Replaced or cancelled by exception row (handled when iterating exception rows)
        continue;
      }
      const endMs = startMs + durationMs;
      if (endMs < fromMs || startMs > toMs) continue;
      expanded.push({
        ...row,
        recurrence_index: index,
        occurrence_id: `${row.id}#${index}`,
        is_recurring: true,
        start_at: new Date(startMs).toISOString(),
        end_at: row.end_at ? new Date(endMs).toISOString() : null,
        occurrence_start_at: new Date(startMs).toISOString(),
        occurrence_end_at: row.end_at ? new Date(endMs).toISOString() : null,
      });
    }
  }

  expanded.sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime());
  return expanded;
}
