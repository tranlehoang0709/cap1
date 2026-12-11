-- plans
SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id='2' AND goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức','luyện phát âm tiếng Tây Ban Nha','luyện đánh vần tiếng Ý') ORDER BY id;

-- tasks
SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent,t.completed_at,t.updated_at,t.result FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức','luyện phát âm tiếng Tây Ban Nha','luyện đánh vần tiếng Ý') ORDER BY t.id;

-- events
SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức','luyện phát âm tiếng Tây Ban Nha','luyện đánh vần tiếng Ý') ORDER BY e.id;

-- receipts
SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức','luyện phát âm tiếng Tây Ban Nha','luyện đánh vần tiếng Ý') AND a.action='pa06.plan.commit' ORDER BY a.id;

-- reminders
SELECT r.id,r.user_id,r.task_id,r.event_id,r.title,r.remind_at,r.advance_minutes,r.status FROM personal_reminders r WHERE r.user_id='2' AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal='luyện đánh vần tiếng Ý' AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%'))) ORDER BY r.id;

-- deliveries
SELECT d.id,d.reminder_id,d.device_id,d.delivery_channel,d.status,d.attempt_count FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id WHERE r.user_id='2' AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal='luyện đánh vần tiếng Ý' AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%'))) ORDER BY d.id;

-- weekly_report_sql
SELECT id,user_id,plan_id,title,status,due_at,completed_at FROM personal_tasks WHERE user_id='2' AND deleted_at IS NULL AND due_at>='2026-12-06 17:00:00' AND due_at<'2026-12-13 17:00:00' ORDER BY due_at,id;

-- elapsed_unfinished_fixture_sessions
SELECT t.id,t.plan_id,t.status,t.due_at FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE t.user_id='2' AND p.goal='luyện nói tiếng Đức' AND t.due_at<UTC_TIMESTAMP() AND t.status IN ('pending','in_progress','partial') ORDER BY t.id;
