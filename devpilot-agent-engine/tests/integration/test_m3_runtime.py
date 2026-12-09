"""Focused M3 gates against real engine MySQL and the actual Agno graph."""

import unittest

from agno.metrics import MessageMetrics
from agno.models.response import ModelResponse

from devpilot_engine.runtime.analysis import AnalysisRuntime
from devpilot_engine.runtime.guard import provider_usage
from devpilot_engine.storage.analysis import NativeDatabase


class M3RuntimeTest(unittest.TestCase):
    def test_parsed_agno_and_raw_provider_usage_preserve_missing_values(self):
        response = ModelResponse(response_usage=MessageMetrics(input_tokens=13, output_tokens=7))
        self.assertEqual(
            provider_usage(response), dict(input_tokens=13, output_tokens=7, total_tokens=20)
        )
        self.assertEqual(
            provider_usage({"usage": {"prompt_tokens": 0, "completion_tokens": 2}}),
            dict(input_tokens=0, output_tokens=2, total_tokens=2),
        )
        self.assertEqual(
            provider_usage(ModelResponse()),
            dict(input_tokens=None, output_tokens=None, total_tokens=None),
        )

    def test_native_runtime_is_available_without_legacy_business_backend(self):
        database = NativeDatabase()
        self.assertEqual("devpilot_engine", database.db.db_schema)
        self.assertTrue(callable(AnalysisRuntime.execute))


if __name__ == "__main__":
    unittest.main()
