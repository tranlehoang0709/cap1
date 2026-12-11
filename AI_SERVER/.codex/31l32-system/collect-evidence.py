import difflib, hashlib, json, shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
files={
 'lan_robot.py':'AI_SERVER/app/api/lan_robot.py',
 'logging.py':'AI_SERVER/app/core/logging.py',
 'robot_transport.py':'AI_SERVER/app/services/robot_transport.py',
 'calendar_voice.py':'AI_SERVER/app/services/calendar_voice.py',
 'tool_registry.py':'AI_SERVER/app/personal_assistant/tool_registry.py',
 'dialogue.py':'AI_SERVER/app/personal_assistant/dialogue.py',
 'planning.py':'AI_SERVER/app/personal_assistant/planning.py',
 'planning_voice.py':'AI_SERVER/app/services/planning_voice.py',
 'live_local.py':'AI_SERVER/app/services/live_local.py',
 'application.cc':'xiaozhi-esp32/main/application.cc',
 'voice-mutation.ts':'BE/src/modules/calendar/voice-mutation.ts'}
records=[]; diffs=[]
for name,relative in files.items():
    snapshot=HERE/'before'/relative
    if snapshot.exists():
        before=snapshot.read_text(encoding='utf-8').splitlines(keepends=True)
    else:
        assert name in ('dialogue.py', 'logging.py')
        # This file was not in the initial snapshot. Only our one added field
        # is reconstructed; do not substitute Git HEAD for others' edits.
        before=(ROOT/relative).read_text(encoding='utf-8').replace(
            "    detail: Literal['proposal', 'conflicts', 'availability'] = 'proposal'\n",'').replace(
            "    'calendar.conflict',\n",'').splitlines(keepends=True)
    after=(ROOT/relative).read_text(encoding='utf-8').splitlines(keepends=True)
    delta=list(difflib.unified_diff(before,after,fromfile='before/'+relative,tofile='after/'+relative))
    diffs.extend(delta)
    records.append({'file':relative,'added':sum(l.startswith('+') and not l.startswith('+++') for l in delta),
                    'deleted':sum(l.startswith('-') and not l.startswith('---') for l in delta),
                    'sha256':hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()})
(HERE/'source.diff').write_text(''.join(diffs),encoding='utf-8')
for name in ('xiaozhi.bin','xiaozhi.elf'):
    source=ROOT/'xiaozhi-esp32/build'/name
    target=HERE/('xiaozhi-31l32'+source.suffix)
    shutil.copyfile(source,target)
    records.append({'artifact':target.name,'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
(HERE/'changes.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
# Proposed additive Backend read metadata. NOT applied to Backend source.
source=ROOT/'BE/src/modules/calendar/voice-mutation.ts'
before=(HERE/'before/BE/src/modules/calendar/voice-mutation.ts').read_text(encoding='utf-8')
old="""  const hits = proposed.map(slot=>overlappingOccurrences(rows,new Date(slot.startMs),new Date(slot.endMs))
    .map(o=>({id:o.occurrence_id,version:rows.find(row=>String(row.id)===o.id)!.version})));"""
new="""  const overlaps = proposed.map(slot=>overlappingOccurrences(rows,new Date(slot.startMs),new Date(slot.endMs)));
  const hits = overlaps.map(matches=>matches.map(o=>({id:o.occurrence_id,version:rows.find(row=>String(row.id)===o.id)!.version})));
  const conflicts = overlaps.flatMap((matches,index)=>matches.map(o=>({
    event_id:o.id,occurrence_id:o.occurrence_id,title:o.title,starts_at:o.start_at,ends_at:o.end_at,timezone:o.timezone,
    proposed_starts_at:new Date(proposed[index].startMs).toISOString(),
    proposed_ends_at:new Date(proposed[index].endMs).toISOString()})));"""
assert old in before
after=before.replace(old,new).replace('return {has_conflict:count>0,conflicting_occurrences:count,total_occurrences:proposed.length,',
    'return {conflicts,has_conflict:count>0,conflicting_occurrences:count,total_occurrences:proposed.length,',1)
delta=difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),
    fromfile='a/BE/src/modules/calendar/voice-mutation.ts',tofile='b/BE/src/modules/calendar/voice-mutation.ts')
(HERE/'backend-contract-PROPOSED-NOT-APPLIED.diff').write_text(''.join(delta),encoding='utf-8')
print(json.dumps(records,indent=2))
