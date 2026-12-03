"""Lifecycle smoke test: reopen, incremental commit, scopes, receipts."""

from __future__ import annotations

import unittest

from support import EngineCase

from cdg import Engine, Scope


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-lifecycle-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def test_reopen_update_and_scopes(self):
        engine = Engine(self.root, write=True)
        engine.add_revision("doc", "r1", b"alpha beta alpha")
        engine.add_revision("other", "o1", b"alpha")
        first = engine.commit_generation()
        engine.close()

        reader = Engine(self.root, write=False)
        self.assertEqual(reader.current_generation, first)
        self.assertEqual(reader.count_phrase("alpha", Scope.active()).total_count, 3)
        self.assertEqual(reader.count_phrase("alpha", Scope.all_history()).total_count, 3)
        self.assertEqual(
            reader.count_phrase("alpha", Scope.revision_range(0, 1)).total_count, 2
        )
        reader.close()

        writer = Engine(self.root, write=True)
        writer.add_revision("doc", "r2", b"alpha alpha beta")
        second = writer.commit_generation()
        result = writer.count_phrase("alpha", Scope.active(), receipt=True)
        self.assertEqual(result.total_count, 3)
        self.assertEqual(result.generation, second)
        self.assertTrue(writer.verify_receipt(result.receipt_id)["verified"])
        evidence = writer.read_evidence(result.receipt_id)
        self.assertEqual(evidence[("doc", "r2")], b"alpha alpha beta")
        pinned = writer.count_phrase("alpha", Scope.active(generation=first))
        self.assertEqual(pinned.total_count, 3)
        writer.close()


if __name__ == "__main__":
    unittest.main()
