SELECT id,user_id,title,goal,status,start_at,target_end_at FROM personal_plans WHERE id=88 AND user_id=2;
SELECT id,plan_id,title,status,progress_percent,due_at,completed_at,result FROM personal_tasks WHERE plan_id=88 AND user_id=2 ORDER BY id;
SELECT id,user_id,title,start_at,end_at,status FROM personal_events WHERE id IN (672,673,674) AND user_id=2;
SELECT id,entity_id,action,metadata,occurred_at FROM audit_logs WHERE actor_user_id=2 AND entity_id='88' AND action LIKE 'pa06.plan.%' ORDER BY id;
