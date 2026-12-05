"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.planningOccurrences = planningOccurrences;
const DAY = 86_400_000;
function wallTime(zone, instant) {
    const parts = Object.fromEntries(zone.formatToParts(instant).map(part => [part.type, Number(part.value)]));
    const value = new Date(0);
    value.setUTCFullYear(parts.year, parts.month - 1, parts.day);
    value.setUTCHours(parts.hour, parts.minute, parts.second, ((instant % 1000) + 1000) % 1000);
    return value.getTime();
}
function instantAt(zone, wall, guess) {
    for (let attempt = 0; attempt < 4; attempt++) {
        const delta = wall - wallTime(zone, guess);
        if (!delta)
            return guess;
        guess += delta;
    }
    throw new Error('Unresolved local recurrence time');
}
function parseRule(value) {
    if (typeof value !== 'string')
        throw new Error('Unsupported recurrence encoding');
    const parts = new Map();
    for (const token of value.replace(/^RRULE:/, '').split(';')) {
        const [key, setting, ...extra] = token.split('=');
        if (extra.length || !setting || parts.has(key) || !['FREQ', 'INTERVAL', 'COUNT', 'UNTIL'].includes(key)) {
            throw new Error('Unsupported recurrence option');
        }
        parts.set(key, setting);
    }
    const freq = parts.get('FREQ');
    if (freq !== 'DAILY' && freq !== 'WEEKLY')
        throw new Error('Unsupported recurrence frequency');
    const number = (key, fallback) => {
        const raw = parts.get(key);
        if (raw === undefined)
            return fallback;
        if (!/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw)) || Number(raw) < 1) {
            throw new Error('Invalid recurrence integer');
        }
        return Number(raw);
    };
    let until = Infinity;
    const rawUntil = parts.get('UNTIL');
    if (rawUntil) {
        const match = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z$/.exec(rawUntil);
        if (!match || parts.has('COUNT'))
            throw new Error('Invalid recurrence limit');
        const iso = `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}.000Z`;
        const value = new Date(iso);
        if (!Number.isFinite(value.getTime()) || value.toISOString() !== iso)
            throw new Error('Invalid recurrence date');
        until = value.getTime();
    }
    return { spacing: number('INTERVAL', 1) * (freq === 'WEEKLY' ? 7 : 1) * DAY,
        count: number('COUNT', Infinity), until };
}
function planningOccurrences(rows, from, to) {
    const blockers = new Set();
    const occurrences = [];
    const replacements = new Map();
    for (const row of rows) {
        if (!row.recurrence_exception)
            continue;
        if (!row.series_id || !Number.isSafeInteger(row.recurrence_index)) {
            blockers.add('calendar_occurrences_and_exceptions');
            continue;
        }
        const indexes = replacements.get(row.series_id) ?? new Set();
        indexes.add(row.recurrence_index);
        replacements.set(row.series_id, indexes);
    }
    const append = (key, left, right) => {
        if (left < to.getTime() && right > from.getTime()) {
            occurrences.push({ key, starts_at: new Date(left).toISOString(), ends_at: new Date(right).toISOString() });
        }
    };
    for (const row of rows) {
        if (row.deleted_at || ['cancelled', 'canceled'].includes(row.status ?? ''))
            continue;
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
            const first = Math.max(0, Math.floor((wallTime(zone, from.getTime() - duration) - wallStart) / rule.spacing));
            for (let index = first; index < rule.count; index++) {
                const guess = start + index * rule.spacing;
                if (guess >= to.getTime() + 2 * DAY)
                    break;
                const left = instantAt(zone, wallStart + index * rule.spacing, guess);
                if (left >= to.getTime() || left > rule.until)
                    break;
                if (!removed?.has(row.recurrence_index + index))
                    append(`${row.id}:${index}`, left, left + duration);
            }
        }
        catch {
            blockers.add('calendar_occurrences_and_exceptions');
        }
    }
    return { occurrences, blockers: [...blockers] };
}
//# sourceMappingURL=planning-occurrences.js.map