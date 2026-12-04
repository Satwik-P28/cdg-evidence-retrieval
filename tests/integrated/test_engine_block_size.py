"""Frame block-size persistence and exactness after reopening."""

from __future__ import annotations

import unittest

from support import EngineCase

from cdg import Engine, Scope


class BlockSizeTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-block-size-")

    def tearDown(self):
        self.case.cleanup()

    def test_checkpointed_store_reopens_and_counts_exactly(self):
        engine = Engine(self.case.root, write=True, frame_block_size=32)
        engine.add_revision("doc", "r1", b"a a a a a")
        engine.add_revision("doc", "r2", b"a a b a a a")
        engine.commit_generation()
        engine.close()

        reader = Engine(self.case.root, write=False)
        self.assertEqual(reader.count_phrase("a a", Scope.active()).total_count, 3)
        self.assertEqual(reader.count_phrase("a a", Scope.all_history()).total_count, 7)
        record = reader._records[("doc", "r2")]
        self.assertEqual(reader._frame(record).block_size, 32)
        reader.close()


if __name__ == "__main__":
    unittest.main()
