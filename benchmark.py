"""Mesure locale reproductible sur entrées identiques, en dehors du moteur Qlik."""

import argparse
import json
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

from engine import aggregate, clean
from model import SNAPSHOTS
from reference import reference
from source import build


def bench(policies, repetitions):
    raw = build(policies=policies)

    def candidate():
        parsed = clean(raw)
        return [row for as_of in SNAPSHOTS for row in aggregate(parsed, as_of)]

    routines = {'transformation_python': candidate, 'reference_sqlite': lambda: reference(raw, SNAPSHOTS)}
    baseline = candidate()
    measurements = {name: [] for name in routines}
    for i in range(repetitions):
        # Alterner l'ordre pour limiter l'effet des caches propres au processus.
        ordered = tuple(routines) if i % 2 == 0 else tuple(reversed(routines))
        for name in ordered:
            start = perf_counter()
            actual = routines[name]()
            measurements[name].append((perf_counter() - start) * 1000)
            if actual != baseline:
                raise ValueError(f'Résultats incohérents pour {name}')
    return {'polices_simulees_hors_cas_demo': policies, 'repetitions': repetitions, 'rows': len(baseline),
            'sources': {table: len(rows) for table, rows in raw.items()}, 'metrics_ms': {
                name: {'mediane': round(median(values), 2), 'p95': round(quantiles(values, n=20, method='inclusive')[18], 2)}
                for name, values in measurements.items()},
            'perimetre': 'Mesure locale des deux chemins à partir des entrées en mémoire. SQLite inclut le chargement de la base en mémoire. Mesure hors Qlik.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policies', type=int, default=1500)
    parser.add_argument('--repeats', type=int, default=15)
    parser.add_argument('--output', type=Path, default=Path('reports/performance-locale.json'))
    args = parser.parse_args()
    if args.repeats < 2 or args.policies < 1:
        parser.error('Prévoir au moins deux répétitions et une police.')
    report = bench(args.policies, args.repeats)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
