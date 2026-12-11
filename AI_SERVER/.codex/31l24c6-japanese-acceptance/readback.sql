-- plans
SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id='2' AND title IN ('học TOEIC','học Python','học tiếng Nhật') ORDER BY id;

-- tasks
SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.title IN ('học TOEIC','học Python','học tiếng Nhật') ORDER BY t.id;

-- events
SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.title IN ('học TOEIC','học Python','học tiếng Nhật') ORDER BY e.id;

-- receipts
SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id='2' AND p.title IN ('học TOEIC','học Python','học tiếng Nhật') AND a.action='pa06.plan.commit' ORDER BY a.id;
