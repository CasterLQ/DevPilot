"""Short database transactions for durable event claims and delivery receipts."""

import uuid

from devpilot_engine.storage.database import database


def claim_event():
    with database() as connection, connection.cursor() as cursor:
        cursor.execute("""SELECT * FROM engine_event WHERE (status='PENDING' AND available_at<=CURRENT_TIMESTAMP(6))
            OR (status='CLAIMED' AND claim_until<CURRENT_TIMESTAMP(6)) ORDER BY execution_id,sequence LIMIT 1 FOR UPDATE SKIP LOCKED""")
        row = cursor.fetchone()
        if row is None:
            return None
        token = str(uuid.uuid4())
        cursor.execute(
            "UPDATE engine_event SET status='CLAIMED',claim_token=%s,claim_until=TIMESTAMPADD(SECOND,15,CURRENT_TIMESTAMP(6)),attempts=attempts+1 WHERE message_id=%s",
            (token, row["message_id"]),
        )
        connection.commit()
    return row, token


def complete_event(message_id, token):
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE engine_event SET status='SENT',claim_token=NULL,claim_until=NULL WHERE message_id=%s AND claim_token=%s",
            (message_id, token),
        )
        connection.commit()


def retry_event(message_id, token):
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE engine_event SET status='PENDING',available_at=TIMESTAMPADD(SECOND,3,CURRENT_TIMESTAMP(6)),claim_token=NULL WHERE message_id=%s AND claim_token=%s",
            (message_id, token),
        )
        connection.commit()
