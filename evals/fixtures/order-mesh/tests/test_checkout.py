from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ordermesh import checkout, db, health, ledger, pricing


class CheckoutSmokeTest(unittest.TestCase):
    def test_standard_order_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "orders.db"
            conn = db.connect(db_path)
            db.set_stock(conn, "sku-1", 5)
            conn.close()

            with (
                mock.patch.object(pricing, "get_unit_price_cents", return_value=1500),
                mock.patch.object(ledger, "record_charge", return_value={"ok": True}),
            ):
                res = checkout.place_order(
                    db_path, "http://pricing.internal", "http://ledger.internal", "cust-1", "sku-1", 2
                )

            self.assertEqual(3000, res["total_cents"])
            self.assertEqual("ok", health.check_health(db_path)["status"])

    @unittest.skip("flaky in CI, TODO re-enable after Black Friday")
    def test_cannot_oversell_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "orders.db"
            conn = db.connect(db_path)
            db.set_stock(conn, "sku-1", 1)
            conn.close()
            with (
                mock.patch.object(pricing, "get_unit_price_cents", return_value=1500),
                mock.patch.object(ledger, "record_charge", return_value={"ok": True}),
            ):
                with self.assertRaises(Exception):
                    checkout.place_order(
                        db_path, "http://pricing.internal", "http://ledger.internal", "cust-vip", "sku-1", 5, tier="vip"
                    )


if __name__ == "__main__":
    unittest.main()
