"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.planningOccurrences = planningOccurrences;
const recurrence_1 = require("../personal-assistant/recurrence");
function planningOccurrences(rows, from, to) {
    const blockers = new Set();
    try {
        const normalized = rows.map(row => {
            if (row.recurrence_exception && (!row.series_id || !Number.isSafeInteger(row.recurrence_index)))
                throw new Error('Missing legacy occurrence identity');
            const event = (0, recurrence_1.eventSeriesRow)(row);
            if (event.recurrence_rule?.byweekday?.length && event.recurrence_rule.freq !== 'WEEKLY')
                throw new Error('Unsupported weekday frequency');
            if (!row.recurrence_exception && (!event.end_at || Date.parse(event.end_at) <= Date.parse(event.start_at)))
                throw new Error('Missing end time');
            return event;
        });
        const occurrences = (0, recurrence_1.expandRecurringEvents)(normalized, from, to).filter(o => !['cancelled', 'canceled'].includes(o.status) && Date.parse(o.start_at) < to.getTime() &&
            Date.parse(o.end_at ?? o.start_at) > from.getTime()).map(o => ({
            key: o.series_id && !o.recurrence_exception ? `${o.id}:${o.recurrence_index}` : o.occurrence_id,
            starts_at: o.start_at, ends_at: o.end_at,
        }));
        return { occurrences, blockers: [] };
    }
    catch (error) {
        blockers.add(error instanceof Error && error.message === 'Missing end time' ?
            'calendar_event_end_time' : 'calendar_occurrences_and_exceptions');
        return { occurrences: [], blockers: [...blockers] };
    }
}
//# sourceMappingURL=planning-occurrences.js.map