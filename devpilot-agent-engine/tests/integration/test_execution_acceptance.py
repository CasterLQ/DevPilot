"""Run inside the isolated engine image with its real MySQL connection."""

import json
import unittest
import uuid

from devpilot_engine.execution import ExecutionRepository, database


class ExecutionAcceptanceTest(unittest.TestCase):
    def expire(self, execution_id):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id=%s",
                (execution_id,),
            )
            connection.commit()

    def test_message_and_execution_deduplication_and_lease_fencing(self):
        repository = ExecutionRepository()
        command = json.loads(
            (repository.schema_dir / "examples/analysis-requested.json").read_text()
        )
        command["message_id"] = "message-" + str(uuid.uuid4())
        command["execution_id"] = "execution-" + str(uuid.uuid4())
        repository.accept(command)
        repository.accept(command)
        alternate = dict(command, message_id="message-" + str(uuid.uuid4()))
        repository.accept(alternate)
        changed = json.loads(json.dumps(alternate))
        changed["payload"]["goal"] = "changed"
        with self.assertRaises(ValueError):
            repository.accept(changed)
        lease = repository.claim(command["execution_id"], "first")
        self.assertIsNotNone(lease)
        self.assertIsNone(repository.claim(command["execution_id"], "second"))
        self.expire(command["execution_id"])
        replacement = repository.claim(command["execution_id"], "second")
        self.assertGreater(replacement["lease_epoch"], lease["lease_epoch"])
        self.assertFalse(repository.start(lease))
        self.assertTrue(repository.start(replacement))
        self.expire(command["execution_id"])
        repository.reap()
        self.assertFalse(repository.finish(replacement, "completed"))
        self.assertEqual("LOST", repository.get(command["execution_id"])["state"])


if __name__ == "__main__":
    unittest.main()
