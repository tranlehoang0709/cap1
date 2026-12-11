-- plans
SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE user_id='2' AND title IN ('PA06 kiểm chứng 10-12 A','PA06 kiểm chứng 10-12 B') ORDER BY id;

-- tasks
SELECT t.id,t.plan_id,t.title,t.status,t.due_at,t.progress_percent FROM personal_tasks t JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.title IN ('PA06 kiểm chứng 10-12 A','PA06 kiểm chứng 10-12 B') ORDER BY t.id;

-- events
SELECT e.id,e.user_id,e.title,e.start_at,e.end_at,e.status FROM personal_events e JOIN personal_tasks t ON CAST(JSON_UNQUOTE(JSON_EXTRACT(t.result,'$.pa06_event_id')) AS UNSIGNED)=e.id AND t.user_id=e.user_id JOIN personal_plans p ON p.id=t.plan_id AND p.user_id=t.user_id WHERE p.user_id='2' AND p.title IN ('PA06 kiểm chứng 10-12 A','PA06 kiểm chứng 10-12 B') ORDER BY e.id;
