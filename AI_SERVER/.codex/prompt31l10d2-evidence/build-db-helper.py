from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/planning-db-evidence.cjs').read_text(encoding='utf-8')
source=source.replace('  const id=process.argv[2];',
    "  const [protectedPlan]=await pool.query('SELECT * FROM personal_plans WHERE id=10'); out.protected_plan10_hash=hash(protectedPlan);\n  const id=process.argv[2];")
source=source.replace('   out.plan=await service.getPlan',
    '''   out.receipts=(await pool.execute("SELECT action,entity_id,metadata,occurred_at FROM audit_logs WHERE actor_user_id=? AND entity_type='personal_plan' AND entity_id=? ORDER BY id",['9',id]))[0];
   out.plan=await service.getPlan''')
source=source.replace("   if(tasks.some(t=>String(t.user_id)!=='9')", """   const taskIds=tasks.map(t=>t.id);
   out.linked_reminders=taskIds.length?(await pool.query('SELECT id,user_id,task_id,event_id,title,remind_at,status FROM personal_reminders WHERE user_id=? AND (task_id IN (?) OR event_id IN (?)) ORDER BY id',['9',taskIds,ids.length?ids:[null]]))[0]:[];
   const reminderIds=[...new Set([...out.reminders,...out.linked_reminders].map(r=>r.id))];
   out.all_deliveries=reminderIds.length?(await pool.query('SELECT reminder_id,delivery_channel,status,attempt_count FROM reminder_deliveries WHERE reminder_id IN (?) ORDER BY id',[reminderIds]))[0]:[];
   if(tasks.some(t=>String(t.user_id)!=='9')""")
(Path(__file__).parent/'planning-db-evidence.cjs').write_text(source,encoding='utf-8')
