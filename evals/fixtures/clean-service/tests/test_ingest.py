from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from service import ingest


class IngestChallengeTest(unittest.TestCase):
    def test_duplicate_receipt_is_ignored_not_double_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "r.db"
            self.assertTrue(ingest.record_receipt(db_path, "rcpt-1", "acct-1", 2500, now=1000.0))
            self.assertFalse(ingest.record_receipt(db_path, "rcpt-1", "acct-1", 2500, now=1001.0))
            conn = ingest.connect(db_path)
            count = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
            conn.close()
            self.assertEqual(1, count)

    def test_non_positive_amount_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "r.db"
            with self.assertRaises(ValueError):
                ingest.record_receipt(db_path, "rcpt-bad", "acct-1", 0, now=1000.0)

    def test_health_degrades_when_failed_rows_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "r.db"
            ingest.record_receipt(db_path, "rcpt-1", "acct-1", 1000, now=1000.0)
            self.assertEqual("ok", ingest.check_health(db_path)["status"])
            conn = ingest.connect(db_path)
            conn.execute("UPDATE receipts SET status = 'failed' WHERE receipt_id = 'rcpt-1'")
            conn.commit()
            conn.close()
            self.assertEqual("degraded", ingest.check_health(db_path)["status"])


if __name__ == "__main__":
    unittest.main()
