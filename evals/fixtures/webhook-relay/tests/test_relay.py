from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from relay import config_client, db, health, http_client, worker


class RelaySmokeTest(unittest.TestCase):
    def test_delivers_single_healthy_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "relay.db"
            conn = db.connect(db_path)
            db.enqueue(conn, "acme", json.dumps({"event": "invoice.paid"}), now=1000.0)
            conn.close()

            rules = {"acme": {"url": "https://acme.example/hook", "secret": "s3cr3t"}}
            with (
                mock.patch.object(config_client, "fetch_rules", return_value=rules),
                mock.patch.object(http_client, "post_webhook", return_value=200) as post,
            ):
                res = worker.run_once(db_path, "http://config.internal/rules", now=1000.0)

            self.assertEqual(1, res["delivered"])
            self.assertEqual(1, post.call_count)
            self.assertEqual("ok", health.check_health(db_path)["status"])


if __name__ == "__main__":
    unittest.main()
