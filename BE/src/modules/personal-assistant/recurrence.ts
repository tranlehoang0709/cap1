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
  recurrence_exceptions?: unknown;
}

export interface ExpandedEventOccurrence extends EventSeriesRow {
  occurrence_id: string;
  is_recurring: boolean;
  occurrence_start_at: string;
  occurrence_end_at: string | null;
  original_start_at?: string;
}

export type OccurrenceOverride = ({start_at:string;end_at:string;cancelled?:never} |
  {cancelled:true;start_at?:string;end_at?:string}) & {title?:string;description?:string|null;location?:string|null};
export type OccurrenceExceptions = {version:1; overrides:Record<string,OccurrenceOverride>;
  series?:{start_at:string;end_at:string};
  bindings?:Record<string,{original_start_at:string;delivery_ids:string[]}>};
export type SeriesChanges = {title?:string;description?:string;location?:string;exceptionsPolicy?:'keep'|'apply'};

/** Runtime JSON contract: original UTC start is immutable, independent of moved time. */
export function occurrenceExceptions(raw:unknown): OccurrenceExceptions {
  const value = typeof raw === 'string' ? JSON.parse(raw) : raw;
  if (value == null || (Array.isArray(value) && !value.length) ||
      (typeof value === 'object' && !Object.keys(value).length)) return {version:1,overrides:{}};
  if (typeof value !== 'object' || Array.isArray(value)) throw new Error('Unsupported occurrence exceptions');
  const data = value as Record<string,any>;
  if (data.version !== 1 || Object.keys(data).some(k=>!['version','overrides','series','bindings'].includes(k)) ||
      !data.overrides || typeof data.overrides !== 'object' || Array.isArray(data.overrides))
    throw new Error('Unsupported occurrence exceptions');
  const instant = (s:unknown) => typeof s === 'string' && Number.isFinite(Date.parse(s)) && new Date(s).toISOString() === s;
  if (data.series !== undefined && (!data.series || typeof data.series!=='object' || Array.isArray(data.series) || Object.keys(data.series).some(k=>!['start_at','end_at'].includes(k)) ||
      !instant(data.series.start_at) || !instant(data.series.end_at) || data.series.end_at<=data.series.start_at))
    throw new Error('Invalid series projection');
  if (data.bindings !== undefined) {
    const deliveryIds=new Set<string>();
    if (!data.bindings || typeof data.bindings!=='object' || Array.isArray(data.bindings)) throw new Error('Invalid reminder bindings');
    for (const [id,b] of Object.entries(data.bindings) as [string,any][]) {
      if (!/^[1-9]\d{0,18}$/.test(id) || !b || Object.keys(b).some(k=>!['original_start_at','delivery_ids'].includes(k)) ||
          !instant(b.original_start_at) || !Array.isArray(b.delivery_ids) || !b.delivery_ids.length ||
          b.delivery_ids.some((d:unknown)=>typeof d!=='string' || !/^[1-9]\d{0,18}$/.test(d) || deliveryIds.has(d)))
        throw new Error('Invalid reminder binding');
      for (const d of b.delivery_ids) {if (deliveryIds.has(d)) throw new Error('Duplicate delivery binding');deliveryIds.add(d);}
    }
  }
  for (const [original,patch] of Object.entries(data.overrides) as [string,any][]) {
    if (!instant(original) || !patch || typeof patch !== 'object' || Array.isArray(patch) ||
        Object.keys(patch).some(k=>!['start_at','end_at','title','description','location','cancelled'].includes(k)) ||
        (patch.cancelled!==undefined && patch.cancelled!==true) ||
        (patch.cancelled ? ((patch.start_at!==undefined && !instant(patch.start_at)) || (patch.end_at!==undefined && !instant(patch.end_at))) :
          (!instant(patch.start_at) || !instant(patch.end_at) || patch.end_at <= patch.start_at)) ||
        ['title','description','location'].some(k=>patch[k] !== undefined && !(k!=='title' && patch[k]===null) &&
          (typeof patch[k] !== 'string' || !patch[k].trim() || patch[k].length > (k==='description'?5000:k==='title'?200:255))))
      throw new Error('Invalid occurrence override');
  }
  return data as OccurrenceExceptions;
}

/** Normalise existing runtime/legacy projections, not a separate recurrence engine. */
export function eventSeriesRow(row:Record<string,any>): EventSeriesRow {
  const iso = (value:any) => value == null ? null : new Date(value).toISOString();
  const rule = parseRecurrenceRule(row.recurrence_rule);
  if (row.recurrence_rule && !rule) throw new Error('Unsupported recurrence rule');
  return {...row,id:String(row.id),user_id:String(row.user_id),plan_id:row.plan_id ?? null,
    plan_title:row.plan_title ?? null,title:row.title ?? '',description:row.description ?? null,
    location:row.location ?? null,start_at:iso(row.start_at ?? row.starts_at)!,
    end_at:iso(row.end_at ?? row.ends_at),status:row.status ?? 'scheduled',timezone:normalizeTimezone(row.timezone),
    series_id:row.series_id ?? null,recurrence_rule:rule,recurrence_index:row.recurrence_index ?? null,
    recurrence_exception:!!row.recurrence_exception,deleted_at:iso(row.deleted_at),
    created_at:iso(row.created_at) ?? '',updated_at:iso(row.updated_at) ?? ''};
}

export function originalOccurrence(row:EventSeriesRow, original:string) {
  if (!row.recurrence_rule || !Number.isFinite(Date.parse(original)) || new Date(original).toISOString() !== original)
    throw new Error('Invalid original occurrence');
  const starts=generateOccurrenceStartMs(Date.parse(row.start_at),row.recurrence_rule,Date.parse(original),row.timezone);
  if (!starts.some(s=>s.startMs===Date.parse(original))) throw new Error('Occurrence is not in the series');
  const patch=occurrenceExceptions(row.recurrence_exceptions).overrides[original];
  const base=seriesTimes(row);
  const shifted=new Date(Date.parse(original)+Date.parse(base.start_at)-Date.parse(row.start_at)).toISOString();
  return {...row,...patch,original_start_at:original,start_at:patch?.start_at ?? shifted,
    status:patch?.cancelled ? 'cancelled' as const : row.status,
    end_at:patch?.end_at ?? (base.end_at ? new Date(Date.parse(shifted)+Date.parse(base.end_at)-Date.parse(base.start_at)).toISOString():null)};
}

export function seriesTimes(row:EventSeriesRow) {
  return occurrenceExceptions(row.recurrence_exceptions).series ?? {start_at:row.start_at,end_at:row.end_at!};
}

/** Keep the database master as the immutable recurrence anchor; update its projection. */
export function projectSeries(row:EventSeriesRow,start:Date,end:Date,changes:SeriesChanges={}) {
  const previous=occurrenceExceptions(row.recurrence_exceptions);
  const originals=Object.keys(previous.overrides);
  if (originals.some(key=>!previous.overrides[key].cancelled) && !changes.exceptionsPolicy) throw new Error('RECURRENCE_POLICY_REQUIRED');
  const base=seriesTimes(row),timeChanged=start.getTime()!==Date.parse(base.start_at) || end.getTime()!==Date.parse(base.end_at);
  const overrides:Record<string,OccurrenceOverride>={};
  for (const original of originals) {
    if (previous.overrides[original].cancelled) {overrides[original]={...previous.overrides[original]};continue;}
    const old=originalOccurrence(row,original);
    let patch:OccurrenceOverride={start_at:old.start_at,end_at:old.end_at!,title:old.title,
      description:old.description,location:old.location};
    if (changes.exceptionsPolicy==='apply') {
      if (timeChanged) {
        const left=Date.parse(original)+start.getTime()-Date.parse(row.start_at);
        patch={...patch,start_at:new Date(left).toISOString(),end_at:new Date(left+end.getTime()-start.getTime()).toISOString()};
      }
      if (changes.title!==undefined && changes.title!==row.title) patch.title=changes.title;
      if (changes.description!==undefined) patch.description=changes.description;
      if (changes.location!==undefined) patch.location=changes.location;
    }
    overrides[original]=patch;
  }
  const state:OccurrenceExceptions={...previous,overrides,series:{start_at:start.toISOString(),end_at:end.toISOString()}};
  occurrenceExceptions(state);
  return {...row,...(changes.title!==undefined?{title:changes.title}:{}),
    ...(changes.description!==undefined?{description:changes.description}:{}),
    ...(changes.location!==undefined?{location:changes.location}:{}),recurrence_exceptions:state};
}

export function overlappingOccurrences(rows:Record<string,any>[], from:Date, to:Date, excludeEventId?:string) {
  return expandRecurringEvents(rows.map(eventSeriesRow),from,to).filter(o=>o.status==='scheduled' &&
    o.id!==excludeEventId && Date.parse(o.start_at)<to.getTime() && Date.parse(o.end_at ?? o.start_at)>from.getTime());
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

/** Calendar-local date projection; never use a UTC string slice for a local day. */
export function localDate(value: Date | string | number, timezone=normalizeTimezone()): string {
  const parts=getLocalParts(+new Date(value),timezone);
  return `${parts.year}-${String(parts.month).padStart(2,'0')}-${String(parts.day).padStart(2,'0')}`;
}

/** Date-only input remains a wall-calendar date. Offset is in local calendar days. */
export function localDateStart(day:string,timezone=normalizeTimezone(),offsetDays=0): Date {
  const [year,month,date]=day.split('-').map(Number);
  const shifted=new Date(Date.UTC(year,month-1,date+offsetDays));
  return new Date(localPartsToUtcMs({year:shifted.getUTCFullYear(),month:shifted.getUTCMonth()+1,
    day:shifted.getUTCDate(),hour:0,minute:0,second:0},timezone));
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
    const base=seriesTimes(row),shift=Date.parse(base.start_at)-masterStartMs;
    const projectedDuration=row.end_at ? Date.parse(base.end_at)-Date.parse(base.start_at):durationMs;
    const seriesExceptions = row.series_id ? exceptionMap.get(row.series_id) : undefined;
    const overrides = occurrenceExceptions(row.recurrence_exceptions).overrides;
    const limit = Math.max(toMs-shift,...Object.keys(overrides).map(Date.parse));
    const starts = generateOccurrenceStartMs(masterStartMs, row.recurrence_rule, limit, row.timezone);
    if (Object.keys(overrides).some(key=>!starts.some(s=>s.startMs===Date.parse(key))))
      throw new Error('Occurrence override no longer belongs to series');

    for (const { index, startMs } of starts) {
      if (seriesExceptions?.has(index)) {
        // Replaced or cancelled by exception row (handled when iterating exception rows)
        continue;
      }
      const original = new Date(startMs).toISOString();
      const patch = overrides[original];
      if (patch?.cancelled) continue;
      const left = patch ? Date.parse(patch.start_at) : startMs+shift;
      const endMs = patch ? Date.parse(patch.end_at) : left+projectedDuration;
      if (endMs < fromMs || left > toMs) continue;
      expanded.push({
        ...row,
        ...patch,
        recurrence_index: index,
        recurrence_exception: !!patch || row.recurrence_exception,
        occurrence_id: `${row.id}@${original}`,
        original_start_at:original,
        is_recurring: true,
        start_at: new Date(left).toISOString(),
        end_at: row.end_at ? new Date(endMs).toISOString() : null,
        occurrence_start_at: new Date(left).toISOString(),
        occurrence_end_at: row.end_at ? new Date(endMs).toISOString() : null,
      });
    }
  }

  expanded.sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime());
  return expanded;
}
