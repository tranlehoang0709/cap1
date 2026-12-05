"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.occurrenceExceptions = occurrenceExceptions;
exports.eventSeriesRow = eventSeriesRow;
exports.originalOccurrence = originalOccurrence;
exports.seriesTimes = seriesTimes;
exports.projectSeries = projectSeries;
exports.overlappingOccurrences = overlappingOccurrences;
exports.normalizeTimezone = normalizeTimezone;
exports.parseRecurrenceRule = parseRecurrenceRule;
exports.generateOccurrenceStartMs = generateOccurrenceStartMs;
exports.expandRecurringEvents = expandRecurringEvents;
function occurrenceExceptions(raw) {
    const value = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (value == null || (Array.isArray(value) && !value.length) ||
        (typeof value === 'object' && !Object.keys(value).length))
        return { version: 1, overrides: {} };
    if (typeof value !== 'object' || Array.isArray(value))
        throw new Error('Unsupported occurrence exceptions');
    const data = value;
    if (data.version !== 1 || Object.keys(data).some(k => !['version', 'overrides', 'series', 'bindings'].includes(k)) ||
        !data.overrides || typeof data.overrides !== 'object' || Array.isArray(data.overrides))
        throw new Error('Unsupported occurrence exceptions');
    const instant = (s) => typeof s === 'string' && Number.isFinite(Date.parse(s)) && new Date(s).toISOString() === s;
    if (data.series !== undefined && (!data.series || typeof data.series !== 'object' || Array.isArray(data.series) || Object.keys(data.series).some(k => !['start_at', 'end_at'].includes(k)) ||
        !instant(data.series.start_at) || !instant(data.series.end_at) || data.series.end_at <= data.series.start_at))
        throw new Error('Invalid series projection');
    if (data.bindings !== undefined) {
        const deliveryIds = new Set();
        if (!data.bindings || typeof data.bindings !== 'object' || Array.isArray(data.bindings))
            throw new Error('Invalid reminder bindings');
        for (const [id, b] of Object.entries(data.bindings)) {
            if (!/^[1-9]\d{0,18}$/.test(id) || !b || Object.keys(b).some(k => !['original_start_at', 'delivery_ids'].includes(k)) ||
                !instant(b.original_start_at) || !Array.isArray(b.delivery_ids) || !b.delivery_ids.length ||
                b.delivery_ids.some((d) => typeof d !== 'string' || !/^[1-9]\d{0,18}$/.test(d) || deliveryIds.has(d)))
                throw new Error('Invalid reminder binding');
            for (const d of b.delivery_ids) {
                if (deliveryIds.has(d))
                    throw new Error('Duplicate delivery binding');
                deliveryIds.add(d);
            }
        }
    }
    for (const [original, patch] of Object.entries(data.overrides)) {
        if (!instant(original) || !patch || typeof patch !== 'object' || Array.isArray(patch) ||
            Object.keys(patch).some(k => !['start_at', 'end_at', 'title', 'description', 'location', 'cancelled'].includes(k)) ||
            (patch.cancelled !== undefined && patch.cancelled !== true) ||
            (patch.cancelled ? ((patch.start_at !== undefined && !instant(patch.start_at)) || (patch.end_at !== undefined && !instant(patch.end_at))) :
                (!instant(patch.start_at) || !instant(patch.end_at) || patch.end_at <= patch.start_at)) ||
            ['title', 'description', 'location'].some(k => patch[k] !== undefined && !(k !== 'title' && patch[k] === null) &&
                (typeof patch[k] !== 'string' || !patch[k].trim() || patch[k].length > (k === 'description' ? 5000 : k === 'title' ? 200 : 255))))
            throw new Error('Invalid occurrence override');
    }
    return data;
}
function eventSeriesRow(row) {
    const iso = (value) => value == null ? null : new Date(value).toISOString();
    const rule = parseRecurrenceRule(row.recurrence_rule);
    if (row.recurrence_rule && !rule)
        throw new Error('Unsupported recurrence rule');
    return { ...row, id: String(row.id), user_id: String(row.user_id), plan_id: row.plan_id ?? null,
        plan_title: row.plan_title ?? null, title: row.title ?? '', description: row.description ?? null,
        location: row.location ?? null, start_at: iso(row.start_at ?? row.starts_at),
        end_at: iso(row.end_at ?? row.ends_at), status: row.status ?? 'scheduled', timezone: normalizeTimezone(row.timezone),
        series_id: row.series_id ?? null, recurrence_rule: rule, recurrence_index: row.recurrence_index ?? null,
        recurrence_exception: !!row.recurrence_exception, deleted_at: iso(row.deleted_at),
        created_at: iso(row.created_at) ?? '', updated_at: iso(row.updated_at) ?? '' };
}
function originalOccurrence(row, original) {
    if (!row.recurrence_rule || !Number.isFinite(Date.parse(original)) || new Date(original).toISOString() !== original)
        throw new Error('Invalid original occurrence');
    const starts = generateOccurrenceStartMs(Date.parse(row.start_at), row.recurrence_rule, Date.parse(original), row.timezone);
    if (!starts.some(s => s.startMs === Date.parse(original)))
        throw new Error('Occurrence is not in the series');
    const patch = occurrenceExceptions(row.recurrence_exceptions).overrides[original];
    const base = seriesTimes(row);
    const shifted = new Date(Date.parse(original) + Date.parse(base.start_at) - Date.parse(row.start_at)).toISOString();
    return { ...row, ...patch, original_start_at: original, start_at: patch?.start_at ?? shifted,
        status: patch?.cancelled ? 'cancelled' : row.status,
        end_at: patch?.end_at ?? (base.end_at ? new Date(Date.parse(shifted) + Date.parse(base.end_at) - Date.parse(base.start_at)).toISOString() : null) };
}
function seriesTimes(row) {
    return occurrenceExceptions(row.recurrence_exceptions).series ?? { start_at: row.start_at, end_at: row.end_at };
}
function projectSeries(row, start, end, changes = {}) {
    const previous = occurrenceExceptions(row.recurrence_exceptions);
    const originals = Object.keys(previous.overrides);
    if (originals.some(key => !previous.overrides[key].cancelled) && !changes.exceptionsPolicy)
        throw new Error('RECURRENCE_POLICY_REQUIRED');
    const base = seriesTimes(row), timeChanged = start.getTime() !== Date.parse(base.start_at) || end.getTime() !== Date.parse(base.end_at);
    const overrides = {};
    for (const original of originals) {
        if (previous.overrides[original].cancelled) {
            overrides[original] = { ...previous.overrides[original] };
            continue;
        }
        const old = originalOccurrence(row, original);
        let patch = { start_at: old.start_at, end_at: old.end_at, title: old.title,
            description: old.description, location: old.location };
        if (changes.exceptionsPolicy === 'apply') {
            if (timeChanged) {
                const left = Date.parse(original) + start.getTime() - Date.parse(row.start_at);
                patch = { ...patch, start_at: new Date(left).toISOString(), end_at: new Date(left + end.getTime() - start.getTime()).toISOString() };
            }
            if (changes.title !== undefined && changes.title !== row.title)
                patch.title = changes.title;
            if (changes.description !== undefined)
                patch.description = changes.description;
            if (changes.location !== undefined)
                patch.location = changes.location;
        }
        overrides[original] = patch;
    }
    const state = { ...previous, overrides, series: { start_at: start.toISOString(), end_at: end.toISOString() } };
    occurrenceExceptions(state);
    return { ...row, ...(changes.title !== undefined ? { title: changes.title } : {}),
        ...(changes.description !== undefined ? { description: changes.description } : {}),
        ...(changes.location !== undefined ? { location: changes.location } : {}), recurrence_exceptions: state };
}
function overlappingOccurrences(rows, from, to, excludeEventId) {
    return expandRecurringEvents(rows.map(eventSeriesRow), from, to).filter(o => o.status === 'scheduled' &&
        o.id !== excludeEventId && Date.parse(o.start_at) < to.getTime() && Date.parse(o.end_at ?? o.start_at) > from.getTime());
}
const WEEKDAY_ORDER = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
const DAY_MS = 86_400_000;
const MAX_EXPANSION_ITERATIONS = 2000;
function normalizeTimezone(tz) {
    const candidate = (tz ?? '').trim() || 'Asia/Ho_Chi_Minh';
    try {
        Intl.DateTimeFormat('en-US', { timeZone: candidate });
        return candidate;
    }
    catch {
        return 'Asia/Ho_Chi_Minh';
    }
}
function parseRecurrenceRule(raw) {
    if (raw === null || raw === undefined || raw === '')
        return null;
    let obj = null;
    if (typeof raw === 'string') {
        const trimmed = raw.trim();
        if (!trimmed)
            return null;
        if (trimmed.startsWith('{')) {
            try {
                obj = JSON.parse(trimmed);
            }
            catch {
                return null;
            }
        }
        else {
            const parts = new Map();
            for (const token of trimmed.replace(/^RRULE:/i, '').split(';')) {
                const [k, v] = token.split('=');
                if (k && v)
                    parts.set(k.toUpperCase(), v.toUpperCase());
            }
            const freq = parts.get('FREQ');
            if (!freq || !['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(freq))
                return null;
            const interval = Math.max(1, Number(parts.get('INTERVAL') ?? 1) || 1);
            const countRaw = parts.get('COUNT');
            const count = countRaw ? Math.max(1, Number(countRaw) || 1) : null;
            const byday = parts.get('BYDAY')?.split(',').filter((d) => WEEKDAY_ORDER.includes(d));
            const untilRaw = parts.get('UNTIL');
            let until = null;
            if (untilRaw) {
                const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})Z?)?$/.exec(untilRaw);
                if (m) {
                    until = `${m[1]}-${m[2]}-${m[3]}T${m[4] ?? '23'}:${m[5] ?? '59'}:${m[6] ?? '59'}.000Z`;
                }
            }
            return {
                freq: freq,
                interval,
                ...(byday && byday.length > 0 ? { byweekday: byday } : {}),
                ...(until ? { until } : {}),
                ...(count ? { count } : {}),
            };
        }
    }
    else if (typeof raw === 'object') {
        obj = raw;
    }
    if (!obj)
        return null;
    const freq = String(obj.freq ?? '').toUpperCase();
    if (!['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(freq))
        return null;
    const interval = Math.max(1, Math.min(365, Math.floor(Number(obj.interval ?? 1) || 1)));
    const byweekday = Array.isArray(obj.byweekday)
        ? Array.from(new Set(obj.byweekday
            .map((d) => String(d).toUpperCase())
            .filter((d) => WEEKDAY_ORDER.includes(d))))
        : undefined;
    const count = obj.count !== null && obj.count !== undefined && Number(obj.count) >= 1
        ? Math.min(500, Math.floor(Number(obj.count)))
        : null;
    let until = null;
    if (typeof obj.until === 'string' && obj.until.trim()) {
        const d = new Date(obj.until.trim());
        if (!Number.isNaN(d.getTime()))
            until = d.toISOString();
    }
    return {
        freq: freq,
        interval,
        ...(byweekday && byweekday.length > 0 ? { byweekday } : {}),
        ...(until ? { until } : {}),
        ...(count ? { count } : {}),
        ...(typeof obj.timezone === 'string' && obj.timezone.trim()
            ? { timezone: normalizeTimezone(obj.timezone) }
            : {}),
    };
}
function getLocalParts(instantMs, timeZone) {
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
    const map = Object.fromEntries(fmt.formatToParts(instantMs).map((p) => [p.type, Number(p.value)]));
    return {
        year: map.year,
        month: map.month,
        day: map.day,
        hour: map.hour === 24 ? 0 : map.hour,
        minute: map.minute,
        second: map.second,
    };
}
function daysInMonth(year, month) {
    return new Date(Date.UTC(year, month, 0)).getUTCDate();
}
function localPartsToUtcMs(parts, timeZone) {
    const targetWall = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second, 0);
    let guess = targetWall;
    for (let i = 0; i < 4; i++) {
        const actual = getLocalParts(guess, timeZone);
        const actualWall = Date.UTC(actual.year, actual.month - 1, actual.day, actual.hour, actual.minute, actual.second, 0);
        const delta = targetWall - actualWall;
        if (delta === 0)
            return guess;
        guess += delta;
    }
    return guess;
}
function weekdayIndexMondayStart(year, month, day) {
    const jsDay = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
    return (jsDay + 6) % 7;
}
function addDaysLocal(parts, deltaDays) {
    const d = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + deltaDays));
    return {
        ...parts,
        year: d.getUTCFullYear(),
        month: d.getUTCMonth() + 1,
        day: d.getUTCDate(),
    };
}
function generateOccurrenceStartMs(masterStartMs, rule, rangeEndMs, fallbackTimezone = 'Asia/Ho_Chi_Minh') {
    const tz = normalizeTimezone(rule.timezone ?? fallbackTimezone);
    const startParts = getLocalParts(masterStartMs, tz);
    const untilMs = rule.until ? new Date(rule.until).getTime() : Infinity;
    const maxCount = rule.count ?? Infinity;
    const hardEndMs = Math.min(rangeEndMs, untilMs);
    const results = [];
    if (masterStartMs > hardEndMs && maxCount <= 0)
        return results;
    if (rule.freq === 'DAILY') {
        for (let idx = 0; idx < MAX_EXPANSION_ITERATIONS; idx++) {
            if (idx >= maxCount)
                break;
            const p = addDaysLocal(startParts, idx * rule.interval);
            const ms = localPartsToUtcMs(p, tz);
            if (ms > hardEndMs)
                break;
            results.push({ index: idx, startMs: ms });
        }
        return results;
    }
    if (rule.freq === 'WEEKLY') {
        const startWd = weekdayIndexMondayStart(startParts.year, startParts.month, startParts.day);
        const selectedDays = rule.byweekday && rule.byweekday.length > 0
            ? rule.byweekday.map((w) => WEEKDAY_ORDER.indexOf(w)).sort((a, b) => a - b)
            : [startWd];
        const weekStartParts = addDaysLocal(startParts, -startWd);
        let idx = 0;
        for (let week = 0; week < MAX_EXPANSION_ITERATIONS; week += rule.interval) {
            for (const wd of selectedDays) {
                const candidateParts = addDaysLocal(weekStartParts, week * 7 + wd);
                const ms = localPartsToUtcMs(candidateParts, tz);
                if (ms < masterStartMs)
                    continue;
                if (ms > hardEndMs || idx >= maxCount)
                    return results;
                results.push({ index: idx, startMs: ms });
                idx++;
            }
            if (week * 7 * DAY_MS + masterStartMs > hardEndMs + 14 * DAY_MS)
                break;
        }
        return results;
    }
    if (rule.freq === 'MONTHLY') {
        let idx = 0;
        for (let step = 0; step < MAX_EXPANSION_ITERATIONS; step++) {
            if (idx >= maxCount)
                break;
            const totalMonths = startParts.year * 12 + (startParts.month - 1) + step * rule.interval;
            const year = Math.floor(totalMonths / 12);
            const month = (totalMonths % 12) + 1;
            if (startParts.day > daysInMonth(year, month))
                continue;
            const ms = localPartsToUtcMs({ ...startParts, year, month, day: startParts.day }, tz);
            if (ms > hardEndMs)
                break;
            results.push({ index: idx, startMs: ms });
            idx++;
        }
        return results;
    }
    let idx = 0;
    for (let step = 0; step < MAX_EXPANSION_ITERATIONS; step++) {
        if (idx >= maxCount)
            break;
        const year = startParts.year + step * rule.interval;
        const month = startParts.month;
        if (startParts.day > daysInMonth(year, month))
            continue;
        const ms = localPartsToUtcMs({ ...startParts, year, month, day: startParts.day }, tz);
        if (ms > hardEndMs)
            break;
        results.push({ index: idx, startMs: ms });
        idx++;
    }
    return results;
}
function expandRecurringEvents(rows, from, to) {
    const fromMs = from.getTime();
    const toMs = to.getTime();
    const exceptionMap = new Map();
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
    const expanded = [];
    for (const row of rows) {
        if (row.deleted_at)
            continue;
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
        const base = seriesTimes(row), shift = Date.parse(base.start_at) - masterStartMs;
        const projectedDuration = row.end_at ? Date.parse(base.end_at) - Date.parse(base.start_at) : durationMs;
        const seriesExceptions = row.series_id ? exceptionMap.get(row.series_id) : undefined;
        const overrides = occurrenceExceptions(row.recurrence_exceptions).overrides;
        const limit = Math.max(toMs - shift, ...Object.keys(overrides).map(Date.parse));
        const starts = generateOccurrenceStartMs(masterStartMs, row.recurrence_rule, limit, row.timezone);
        if (Object.keys(overrides).some(key => !starts.some(s => s.startMs === Date.parse(key))))
            throw new Error('Occurrence override no longer belongs to series');
        for (const { index, startMs } of starts) {
            if (seriesExceptions?.has(index)) {
                continue;
            }
            const original = new Date(startMs).toISOString();
            const patch = overrides[original];
            if (patch?.cancelled)
                continue;
            const left = patch ? Date.parse(patch.start_at) : startMs + shift;
            const endMs = patch ? Date.parse(patch.end_at) : left + projectedDuration;
            if (endMs < fromMs || left > toMs)
                continue;
            expanded.push({
                ...row,
                ...patch,
                recurrence_index: index,
                recurrence_exception: !!patch || row.recurrence_exception,
                occurrence_id: `${row.id}@${original}`,
                original_start_at: original,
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
//# sourceMappingURL=recurrence.js.map