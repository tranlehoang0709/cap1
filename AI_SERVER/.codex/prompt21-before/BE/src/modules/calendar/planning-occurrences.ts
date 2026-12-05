import { eventSeriesRow, expandRecurringEvents } from '../personal-assistant/recurrence';
type EventRow = {
  id: string; starts_at: Date | string; ends_at?: Date | string | null; timezone?: string;
  status?: string; deleted_at?: unknown; recurrence_rule?: unknown; series_id?: string;
  recurrence_index?: number; recurrence_exception?: boolean | number;
  recurrence_exceptions?: unknown;
};

/** Planning consumes the same recurrence/exception engine as calendar queries and readback. */
export function planningOccurrences(rows: EventRow[], from:Date, to:Date) {
  const blockers=new Set<string>();
  try {
    const normalized=rows.map(row=>{
      if (row.recurrence_exception && (!row.series_id || !Number.isSafeInteger(row.recurrence_index)))
        throw new Error('Missing legacy occurrence identity');
      const event=eventSeriesRow(row);
      if (event.recurrence_rule?.byweekday?.length && event.recurrence_rule.freq!=='WEEKLY')
        throw new Error('Unsupported weekday frequency');
      if (!row.recurrence_exception && (!event.end_at || Date.parse(event.end_at)<=Date.parse(event.start_at)))
        throw new Error('Missing end time');
      return event;
    });
    const occurrences=expandRecurringEvents(normalized,from,to).filter(o=>
      !['cancelled','canceled'].includes(o.status) && Date.parse(o.start_at)<to.getTime() &&
      Date.parse(o.end_at ?? o.start_at)>from.getTime()).map(o=>({
        key:o.series_id && !o.recurrence_exception ? `${o.id}:${o.recurrence_index}` : o.occurrence_id,
        starts_at:o.start_at,ends_at:o.end_at!,
      }));
    return {occurrences,blockers:[] as string[]};
  } catch (error) {
    blockers.add(error instanceof Error && error.message==='Missing end time' ?
      'calendar_event_end_time' : 'calendar_occurrences_and_exceptions');
    return {occurrences:[],blockers:[...blockers]};
  }
}
