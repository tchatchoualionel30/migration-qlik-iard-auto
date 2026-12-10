from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engine import aggregate, clean, latest
from model import SNAPSHOTS
from pipeline import audit, indicators, run
from reference import reference
import release_gate
from source import build, write


class RecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = build()
        cls.prepared = clean(cls.raw)

    def test_complete_recipe(self):
        actual = [row for asof in SNAPSHOTS for row in aggregate(self.prepared, asof)]
        checks = audit(reference(self.raw, SNAPSHOTS), actual)
        self.assertEqual(len(checks), 2427)
        self.assertTrue(all(check['status'] == 'PASS' for check in checks))
        totals = indicators(actual, {'Arrete': '2026-01-31'})
        self.assertEqual((totals['Sinistres'], totals['PrimeAcquiseCentimes'], totals['ChargesCentimes']),
                         (354, 67639435, 66730694))

    def test_late_revision_and_duplicate_replay(self):
        early = latest(self.prepared['reglements'], 'reglement', SNAPSHOTS[0])
        late = latest(self.prepared['reglements'], 'reglement', SNAPSHOTS[1])
        s1, s2 = (latest(self.prepared['sinistres'], 'sinistre', stamp)['SIN-DEMO'] for stamp in SNAPSHOTS)
        self.assertEqual(early['REG-DEMO-1']['montant'] + early['REG-DEMO-2']['montant'], 65000)
        self.assertEqual(late['REG-DEMO-1']['montant'] + late['REG-DEMO-2']['montant'], 70000)
        self.assertEqual(s1['provision'], 90000)
        self.assertEqual(s2['date_cloture'], date(2026, 1, 11))

    def test_fault_fails_recipe_and_blocks_release(self):
        with TemporaryDirectory() as working:
            root = Path(working)
            write(root / 'src', self.raw)
            result = run(root / 'src', root / 'data', root / 'qlik', root / 'reports', True)
            self.assertEqual(result['summary']['failed'], 280)
            with self.assertRaisesRegex(ValueError, '280 contrôle'):
                release_gate.assess((root / 'reports/recette.json').read_bytes(),
                                    (root / 'data/kpis_iard.csv').read_bytes(), SNAPSHOTS[-1])

    def test_contradictory_duplicate_is_rejected(self):
        data = build(policies=12)
        chosen = next(row for row in data['reglements'] if row['reglement'] == 'REG-DEMO-1')
        data['reglements'].append({**chosen, 'montant': chosen['montant'] + 10})
        with self.assertRaisesRegex(ValueError, 'Versions contradictoires'):
            clean(data)

    def test_export_is_required_to_match_the_receipt(self):
        with TemporaryDirectory() as working:
            root = Path(working)
            write(root / 'src', self.raw)
            run(root / 'src', root / 'data', root / 'qlik', root / 'reports')
            report, csv_body = (root / 'reports/recette.json').read_bytes(), (root / 'data/kpis_iard.csv').read_bytes()
            self.assertEqual(release_gate.assess(report, csv_body, SNAPSHOTS[-1])['decision'], 'GO')
            with self.assertRaisesRegex(ValueError, 'empreinte'):
                release_gate.assess(report, csv_body + b'\n', SNAPSHOTS[-1])


if __name__ == '__main__':
    unittest.main()
