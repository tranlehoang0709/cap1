import os
from pathlib import Path
exec(Path(os.environ['AIVA_31K_DIR']).joinpath('dispatcher.py').read_text(encoding='utf-8-sig').split('async def main():')[0])
async def main():
 async with httpx.AsyncClient(base_url=BASE,timeout=12,trust_env=False) as http:
  v=await login(http,'owner','9','4')
  suffix=uuid4().hex[:5]
  names=['học tiếng Nhật '+suffix,'học tiếng Anh '+suffix]
  for title,h in zip(names,[7,19]):
   await v.say(f'T\u1ea1o l\u1ecbch {title} ng\u00e0y mai t\u1eeb {h}:00 \u0111\u1ebfn {h+1}:00')
   draft=next(iter(v.flow._drafts.values()))
   if draft.get('has_conflict'): await v.say('Xác nhận lưu dù trùng lịch')
   else: await v.confirm()
   await v.say('Đổi thời gian nhắc sang trước 30 phút')
   await v.confirm()
   assert len(snapshot(title))==2
  title=names[0]; untouched=snapshot(names[1]);before=snapshot(title)
  print('BEFORE',json.dumps(before))
  await v.say(f'Ngày mai tôi có lịch {title} khi nào?')
  await v.say(f'Hello, dời lịch {title} của ngày mai sáng 9h tới 10h sáng.')
  assert snapshot(title)==before
  for query in ('Ngày mai tôi có những lịch trình gì?', 'Kiểm tra lịch trình ngày mai của tôi.',
                'Kiểm tra toàn bộ lịch ngày mai của tôi.'):
   answer=await v.say(query)
   assert names[0] in answer and names[1] in answer, answer
   assert snapshot(title)==before
  draft=next(iter(v.flow._drafts.values()))
  if draft.get('has_conflict'):await v.say('Xác nhận lưu dù trùng lịch')
  else:await v.confirm()
  moved=snapshot(title);print('MOVED',json.dumps(moved))
  assert all(r['start_at'].endswith('02:00:00') and r['remind_at'].endswith('01:30:00') for r in moved)
  assert [(r['event_id'],r['reminder_id']) for r in moved]==[(r['event_id'],r['reminder_id']) for r in before]
  await v.confirm();assert snapshot(title)==moved
  await v.say(f'Dời lịch {title} của ngày mai sang ngày kia')
  await v.say('Từ chối');assert snapshot(title)==moved
  await v.say(f'Đổi tên lịch {title} thành {title} New')
  await v.confirm()
  renamed=snapshot(title);print('RENAMED',json.dumps(renamed))
  assert all(r['title'].casefold()==(title+' New').casefold() for r in renamed)
  await v.say(f'Xóa lịch {title} New của ngày mai')
  assert snapshot(title)==renamed
  await v.confirm()
  deleted=snapshot(title);print('DELETED',json.dumps(deleted))
  assert all(r['deleted_at'] and r['reminder_status']=='cancelled' and r['delivery_status']=='cancelled' for r in deleted)
  await v.confirm();assert snapshot(title)==deleted
  assert snapshot(names[1])==untouched
  print('PASS')
asyncio.run(main())
