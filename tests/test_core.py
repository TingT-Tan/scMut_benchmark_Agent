"""Focused checks for retained metric semantics and query permission boundaries."""

import unittest
from scmut_bench_agent.engine import metrics
from scmut_bench_agent.chat_client import Client, DEFAULT_LABELS


class RetainedBehavior(unittest.TestCase):
    def test_distinct_truth_and_call_tp(self):
        result = metrics(3, 1, 2, tp_truth=2)
        self.assertEqual(result["precision"], 0.75)
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["f1"], 0.6)

    def test_undefined_metrics(self):
        result = metrics(0, 0, 0)
        self.assertIsNone(result["precision"])
        self.assertIsNone(result["recall"])
        self.assertIsNone(result["f1"])

    def test_query_filter_and_permission_boundary(self):
        client = Client.__new__(Client)
        client.labels = DEFAULT_LABELS
        client.run_id = "synthetic"
        client.rows = [
            dict(
                sample=s,
                caller="Monopogen",
                reference_id="WES_hap_PASS3",
                precision="0.5",
                recall="1.0",
                f1="0.6666666666666666",
            )
            for s in ["Demo1", "Demo2"]
        ]
        client.scope = {"samples": ["Demo1", "Demo2"], "reference": "GATK-only"}
        for name, args in [
            ("shell", {}),
            ("query_metrics", {"path": "/tmp/x"}),
            ("filter_results", {"samples": ["missing"]}),
            ("filter_results", {"samples": []}),
        ]:
            with self.assertRaises(ValueError):
                client.tool(name, args)
        client.tool("filter_results", {"samples": ["Demo1"]})
        result = client.tool("query_metrics", {})
        self.assertEqual(result["selection"]["reference"], "GATK-only")
        self.assertEqual(result["rows"][0]["N"], 1)


if __name__ == "__main__":
    unittest.main()
