"""Rejoue une recette bloquante, une bascule et un retour arrière sur fichiers isolés."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import release_gate
from model import SNAPSHOTS
from pipeline import run
from source import build, write


def demo():
    with TemporaryDirectory() as working:
        root = Path(working)
        state = root / 'versions-locales'

        def replay(version, policies, fault=False):
            path = root / version
            write(path / 'sources', build(policies=policies))
            result = run(path / 'sources', path / 'target', path / 'qlik', path / 'reports', fault)
            return ((path / 'reports/recette.json').read_bytes(), (path / 'target/kpis_iard.csv').read_bytes(),
                    result['summary']['failed'])

        v1_report, v1_csv, _ = replay('v1', 1500)
        v1 = release_gate.publish(state, 'v1', 'Recette fictive', v1_report, v1_csv, SNAPSHOTS[-1])
        duplicate_report, duplicate_csv, count = replay('v2-defect', 1600, True)
        try:
            release_gate.publish(state, 'v2', 'Recette fictive', duplicate_report, duplicate_csv, SNAPSHOTS[-1])
        except ValueError:
            refused = release_gate.status(state)
        else:
            raise RuntimeError('La version présentant des paiements multipliés a été activée.')
        v2_report, v2_csv, _ = replay('v2-fixed', 1600)
        v2 = release_gate.publish(state, 'v2', 'Recette fictive', v2_report, v2_csv, SNAPSHOTS[-1])
        rollback = release_gate.rollback(state, 'v1', 'Recette fictive')
        assert v1_csv != v2_csv and [item['version'] for item in (v1, refused, v2, rollback)] == ['v1', 'v1', 'v2', 'v1']
        return {'scope': release_gate.EVIDENCE_SCOPE, 'steps': [
            {'action': 'publication', 'decision': 'GO', 'version_active': v1['version']},
            {'action': 'candidat avec fan-out', 'decision': 'NO_GO', 'version_active': refused['version'], 'ecarts': count},
            {'action': 'publication après correction', 'decision': 'GO', 'version_active': v2['version']},
            {'action': 'retour arrière vérifié', 'decision': 'GO', 'version_active': rollback['version']},
        ]}


if __name__ == '__main__':
    output = Path(__file__).with_name('reports') / 'bascule-simulee.json'
    output.parent.mkdir(exist_ok=True)
    evidence = json.dumps(demo(), indent=2, ensure_ascii=False) + '\n'
    output.write_text(evidence, encoding='utf-8')
    print(evidence, end='')
