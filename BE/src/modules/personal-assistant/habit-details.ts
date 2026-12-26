// Parse only explicit trailing time qualifiers on an already classified habit.
export function habitDetails(content: string) {
  const text = content.trim().normalize('NFC').replace(/[.!]$/, '').trim();
  let activity = text;
  const freq = /\s+(?:hằng|hàng|mỗi)\s+(ngày|tuần|tháng)$/iu.exec(activity);
  const frequency = freq ? ({ngày:'DAILY', tuần:'WEEKLY', tháng:'MONTHLY'} as Record<string,string>)[freq[1].toLowerCase()] : null;
  if (freq) activity = activity.slice(0, freq.index);
  const part = /\s+(?:vào\s+)?(?:buổi\s+)?(sáng|trưa|chiều|tối)$/iu.exec(activity);
  const period = part ? ({sáng:'MORNING', trưa:'NOON', chiều:'AFTERNOON', tối:'EVENING'} as Record<string,string>)[part[1].toLowerCase()] : null;
  const base = part ? activity.slice(0, part.index) : activity;
  const clock = /\s+(?:(?:vào\s+)?lúc\s+)?([01]?\d|2[0-3])(?::([0-5]\d)|\s*(?:giờ|h)(?:\s*([0-5]?\d)(?:\s*phút)?)?)$/iu.exec(base);
  let time: string | null = null;
  if (clock && !/\d/.test(base.slice(0, clock.index))) {
    let hour = Number(clock[1]);
    if ((period === 'AFTERNOON' || period === 'EVENING' || (period === 'NOON' && hour === 1)) && hour > 0 && hour < 12) hour += 12;
    const valid = period === 'MORNING' ? hour < 12 :
      period === 'NOON' ? hour >= 11 && hour <= 13 :
      period === 'AFTERNOON' ? hour >= 12 && hour <= 18 :
      period === 'EVENING' ? hour >= 18 || hour === 0 :
      Boolean(clock[2]) || hour === 0 || hour > 12;
    if (valid) {
      time = String(hour).padStart(2,'0') + ':' + (clock[2] ?? clock[3] ?? '00').padStart(2,'0');
      activity = base.slice(0,clock.index);
    }
  } else if (part && /(?:vào\s+)?buổi\s+/iu.test(part[0])) {
    activity = base;
  }
  const explicitPeriod = clock ? time !== null : activity === base;
  return {activity, time, period: explicitPeriod ? period : null, frequency};
}

export function habitColumns(key: string, content: string, supplied?: Record<string,string|null>) {
  if (!key.startsWith('habit.item.')) return [null,null,null,null];
  const parsed = habitDetails(content);
  return [supplied?.period ?? parsed.period, supplied?.time ?? parsed.time,
    supplied?.frequency ?? parsed.frequency, supplied?.recurrence ?? null];
}
