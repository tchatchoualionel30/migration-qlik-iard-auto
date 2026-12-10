from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from release_gate import assess, publish, rollback, sha256_hex, status


SNAPSHOT = date(2026, 1, 31)
PAYLOAD = b"Caisse,Sinistres\nNord,7\n"
NEXT_PAYLOAD = b"Caisse,Sinistres\nNord,8\n"


def report(payload=PAYLOAD, *, outcome="PASS", generated_at=None):
    timestamp = generated_at or datetime.now(timezone.utc)
    return json.dumps({
        "snapshot": SNAPSHOT.isoformat(), "generated_at": timestamp.isoformat(),
        "payload_sha256": sha256_hex(payload),
        "rows": [{"scenario": "Nord", "metric": "Sinistres", "status": outcome,
                  "expected": 7, "actual": 7 if outcome == "PASS" else 8}],
    }).encode("utf-8")


class ReleaseGateTests(unittest.TestCase):
    def test_exact_fresh_csv_and_passing_recipe_return_go(self):
        self.assertEqual(assess(report(), PAYLOAD, SNAPSHOT)["decision"], "GO")
        with self.assertRaisesRegex(ValueError, "date d'arrêté"):
            assess(report(), PAYLOAD, date(2026, 2, 1))
        with self.assertRaisesRegex(ValueError, "empreinte du CSV"):
            assess(report(), NEXT_PAYLOAD, SNAPSHOT)
        with self.assertRaisesRegex(ValueError, r"contrôle\(s\) bloquant"):
            assess(report(outcome="FAIL"), PAYLOAD, SNAPSHOT)

    def test_expired_or_future_report_is_excluded(self):
        now = datetime.now(timezone.utc)
        for timestamp in (now - timedelta(hours=49), now + timedelta(minutes=6)):
            with self.subTest(timestamp=timestamp):
                with self.assertRaisesRegex(ValueError, "expirée ou datée"):
                    assess(report(generated_at=timestamp), PAYLOAD, SNAPSHOT, now=now)

    def test_releases_are_immutable_and_rollback_preserves_prior_version(self):
        with TemporaryDirectory() as temporary:
            state = Path(temporary)
            first = report()
            second = report(NEXT_PAYLOAD)
            self.assertEqual(status(state)["status"], "EMPTY")
            activation = publish(state, "v1", "Recette démo", first, PAYLOAD, SNAPSHOT)
            repeated = publish(state, "v1", "Recette démo", first, PAYLOAD, SNAPSHOT)
            self.assertEqual(activation, repeated)
            with self.assertRaisesRegex(ValueError, "occupe déjà"):
                publish(state, "v1", "Recette démo", second, NEXT_PAYLOAD, SNAPSHOT)
            with self.assertRaisesRegex(ValueError, "bloquant"):
                publish(state, "v2", "Recette démo", report(outcome="FAIL"), PAYLOAD, SNAPSHOT)
            self.assertEqual(status(state)["version"], "v1")
            self.assertFalse((state / "versions" / "v2").exists())
            publish(state, "v2", "Recette démo", second, NEXT_PAYLOAD, SNAPSHOT)
            self.assertEqual(status(state)["version"], "v2")
            self.assertEqual(rollback(state, "v1", "Recette démo")["action"], "rollback")
            self.assertEqual(status(state)["version"], "v1")

    def test_rollback_rejects_modified_stock_without_touching_active_pointer(self):
        with TemporaryDirectory() as temporary:
            state = Path(temporary)
            publish(state, "v1", "Recette démo", report(), PAYLOAD, SNAPSHOT)
            publish(state, "v2", "Recette démo", report(NEXT_PAYLOAD), NEXT_PAYLOAD, SNAPSHOT)
            (state / "versions" / "v1" / "kpis_iard.csv").write_bytes(NEXT_PAYLOAD)
            with self.assertRaisesRegex(ValueError, "intégrité"):
                rollback(state, "v1", "Recette démo")
            self.assertEqual(status(state)["version"], "v2")


if __name__ == "__main__":
    unittest.main()
