-- plans
SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id='2' AND goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức') ORDER BY id;

-- tasks
SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent,t.completed_at,t.updated_at,t.result FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức') ORDER BY t.id;

-- events
SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức') ORDER BY e.id;

-- receipts
SELECT a.id,a.entity_id,a.action,a.occurred_at,JSON_UNQUOTE(JSON_EXTRACT(a.metadata,'$.operation_id')) AS operation_id,JSON_EXTRACT(a.metadata,'$.event_ids') AS event_ids,JSON_EXTRACT(a.metadata,'$.binding.deviceId') AS device_id,JSON_EXTRACT(a.metadata,'$.binding.sessionId') AS session_id FROM audit_logs a JOIN personal_plans p ON p.id=a.entity_id AND p.user_id=a.actor_user_id WHERE a.actor_user_id='2' AND p.goal IN ('học TOEIC','học Python','học tiếng Nhật','luyện nghe tiếng Hàn','luyện nói tiếng Đức') AND a.action='pa06.plan.commit' ORDER BY a.id;

-- reminders
SELECT r.id,r.user_id,r.task_id,r.event_id,r.title,r.remind_at,r.advance_minutes,r.status FROM personal_reminders r WHERE r.user_id='2' AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal='luyện nói tiếng Đức' AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%'))) ORDER BY r.id;

-- deliveries
SELECT d.id,d.reminder_id,d.device_id,d.delivery_channel,d.status,d.attempt_count FROM reminder_deliveries d JOIN personal_reminders r ON r.id=d.reminder_id WHERE r.user_id='2' AND EXISTS (SELECT 1 FROM personal_plans p LEFT JOIN personal_tasks t ON t.plan_id=p.id AND t.user_id=p.user_id WHERE p.user_id=r.user_id AND p.goal='luyện nói tiếng Đức' AND (r.task_id=t.id OR r.event_id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) OR r.title LIKE CONCAT('[PA-06:deadline:',p.id,':%'))) ORDER BY d.id;

-- weekly_report_sql
SELECT id,user_id,plan_id,title,status,due_at,completed_at FROM personal_tasks WHERE user_id='2' AND deleted_at IS NULL AND due_at>='2026-12-06 17:00:00' AND due_at<'2026-12-13 17:00:00' ORDER BY due_at,id;

-- elapsed_unfinished_fixture_sessions
SELECT t.id,t.plan_id,t.status,t.due_at FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE t.user_id='2' AND p.goal='luyện nói tiếng Đức' AND t.due_at<UTC_TIMESTAMP() AND t.status IN ('pending','in_progress','partial') ORDER BY t.id;

-- schema_status
SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('personal_plans','personal_tasks','personal_events','personal_reminders','reminder_deliveries') AND COLUMN_NAME IN ('status','plan_id','event_id','task_id','result','completed_at') ORDER BY TABLE_NAME,ORDINAL_POSITION;

-- completed_task_reminders
SELECT t.id AS task_id,t.plan_id,t.status AS task_status,e.id AS event_id,e.status AS event_status,r.id AS reminder_id,r.title,r.status AS reminder_status,r.remind_at,r.advance_minutes,d.id AS delivery_id,d.delivery_channel,d.status AS delivery_status,d.attempt_count FROM personal_tasks t LEFT JOIN personal_events e ON e.user_id=t.user_id AND e.id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) LEFT JOIN personal_reminders r ON r.user_id=t.user_id AND (r.task_id=t.id OR r.event_id=e.id) LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE t.user_id=2 AND t.plan_id IN (84,85,86,87,88) AND t.status='completed' ORDER BY t.id,r.id,d.id;

-- elapsed_sessions
SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.step_order AS session_number FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE t.user_id=2 AND t.deleted_at IS NULL AND p.status<>'cancelled' AND t.due_at<UTC_TIMESTAMP() ORDER BY t.plan_id,t.step_order,t.id;

-- warning_rows
SELECT r.id,r.title,r.task_id,r.event_id,r.status,r.remind_at,r.advance_minutes,d.delivery_channel,d.status AS delivery_status,d.attempt_count FROM personal_reminders r LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.user_id=2 AND (r.title LIKE '[PA-06:deadline:%' OR r.title LIKE '[PA-22:%') ORDER BY r.id,d.id;

-- clock
SELECT UTC_TIMESTAMP() AS utc_now,CONVERT_TZ(UTC_TIMESTAMP(),'+00:00','+07:00') AS vietnam_now,CONVERT_TZ(TIMESTAMP(DATE(CONVERT_TZ(UTC_TIMESTAMP(),'+00:00','+07:00')),'23:00:00'),'+07:00','+00:00') AS daily_cutoff_utc;

-- task_statuses
SELECT status,COUNT(*) AS count,MIN(progress_percent) AS min_progress,MAX(progress_percent) AS max_progress FROM personal_tasks WHERE user_id=2 AND deleted_at IS NULL GROUP BY status;

-- before_after_event_completion
SELECT t.id AS task_id,t.plan_id,t.status,t.completed_at,e.id AS event_id,e.start_at,e.end_at,e.status AS event_status,IF(t.completed_at<e.start_at,'before_start',IF(t.completed_at>e.end_at,'after_end','during_event')) AS completion_timing FROM personal_tasks t JOIN personal_events e ON e.user_id=t.user_id AND e.id=CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED) WHERE t.user_id=2 AND t.plan_id IN (84,85,86,87,88) AND t.status='completed' ORDER BY t.id;

-- pa15_alerts
SELECT r.id,r.task_id,r.title,r.status,r.remind_at,d.delivery_channel,d.status AS delivery_status FROM personal_reminders r LEFT JOIN reminder_deliveries d ON d.reminder_id=r.id WHERE r.user_id=2 AND r.title LIKE '%[PA-15:%' ORDER BY r.id,d.id;

-- result_columns
SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('personal_tasks','personal_plans','personal_events') AND (COLUMN_NAME LIKE '%confirm%' OR COLUMN_NAME LIKE '%result%' OR COLUMN_NAME LIKE '%status%' OR COLUMN_NAME LIKE '%complete%') ORDER BY TABLE_NAME,ORDINAL_POSITION;
