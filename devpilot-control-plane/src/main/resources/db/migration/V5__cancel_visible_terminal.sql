UPDATE task_event e JOIN analysis_task t ON e.task_id=t.task_id
SET e.event_type='execution.cancelled.v1',
    e.payload=JSON_SET(e.payload,
      '$.event.message_type','execution.cancelled.v1',
      '$.event.payload',JSON_OBJECT('reason','user_requested','task_completed',CAST('false' AS JSON)))
WHERE t.lifecycle='CANCELLED' AND e.event_type='execution.finished.v1';
