"""Construit les données de démonstration et la recette de migration reproductible."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from time import perf_counter

import native
import source
from engine import aggregate, clean
from model import CAISSES, DIMENSIONS, GARANTIES, METRICS, OUTPUT_FIELDS, SNAPSHOTS
from reference import reference


ROOT = Path(__file__).resolve().parent
DERIVED = ('Ratio_SP_ppm', 'Frequence_100_vehicules_annees', 'Delai_moyen_jours')


def indicators(rows: list[dict], filters: dict) -> dict:
    relevant = [row for row in rows if all(row.get(name) == value for name, value in filters.items())]
    value = {column: sum(row[column] for row in relevant) for column in METRICS}

    def divide(numerator, denominator, scale=1):
        return round(value[numerator] * scale / value[denominator], 4) if value[denominator] else None

    return {**value, 'Ratio_SP_ppm': divide('ChargesCentimes', 'PrimeAcquiseCentimes', 1_000_000),
            'Frequence_100_vehicules_annees': divide('Sinistres', 'JoursCouverts', 36500),
            'Delai_moyen_jours': divide('DelaiClotureJours', 'SinistresClos')}


def scenario_filters():
    for snap in map(str, SNAPSHOTS):
        prefix = {'Arrete': snap}
        label = f'Arrêté {snap}'
        yield label, prefix
        yield f'{label} / aucun résultat', {**prefix, 'Caisse': 'Caisse inexistante'}
        for caisse in CAISSES:
            yield f'{label} / {caisse}', {**prefix, 'Caisse': caisse}
        for garantie in GARANTIES:
            yield f'{label} / {garantie}', {**prefix, 'Garantie': garantie}
        for mois in ('2025-01', '2025-06', '2025-12'):
            yield f'{label} / {mois}', {**prefix, 'Mois': mois}
        for caisse, garantie in product(CAISSES, GARANTIES):
            yield f'{label} / décembre / {caisse} / {garantie}', {
                **prefix, 'Mois': '2025-12', 'Caisse': caisse, 'Garantie': garantie,
            }


def read_native(path: Path) -> list[dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        data = csv.DictReader(stream)
        if tuple(data.fieldnames or ()) != OUTPUT_FIELDS:
            raise ValueError(f'Colonnes inattendues dans {path}')
        return [{**{name: row[name] for name in DIMENSIONS}, **{name: int(row[name]) for name in METRICS}}
                for row in data]


def audit(expected: list[dict], actual: list[dict]) -> list[dict]:
    rows = []

    def check(scenario, metric, before, after, scope='Agrégat'):
        rows.append(dict(scenario=scenario, metric=metric, expected=before, actual=after,
                         status='PASS' if before == after else 'FAIL', scope=scope))

    def indexed(values):
        return {tuple(row[name] for name in DIMENSIONS): row for row in values}

    ref, target = indexed(expected), indexed(actual)
    check('Intégrité de l’export', 'Nombre de cellules', len(expected), len(actual), 'Structure')
    check('Intégrité de l’export', 'Dédoublonnage des clés', len(actual), len(target), 'Structure')
    check('Intégrité de l’export', 'Périmètre des clés identique', True, set(ref) == set(target), 'Structure')
    for key in sorted(ref):
        for measure in METRICS:
            check(' / '.join(key), measure, ref[key][measure], target.get(key, {}).get(measure), 'Cellule')
    for label, selection in scenario_filters():
        before, after = indicators(expected, selection), indicators(actual, selection)
        for measure, target_value in before.items():
            check(label, measure, target_value, after[measure])
    return rows


def make_report(output: Path, payload: Path, data: dict, expected: list[dict], actual: list[dict], timings: dict) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    rows = audit(expected, actual)
    summary = {
        'tested': len(rows), 'passed': sum(item['status'] == 'PASS' for item in rows),
        'failed': sum(item['status'] == 'FAIL' for item in rows),
        'scenarios': sum(1 for _ in scenario_filters()), 'export_rows': len(actual),
    }
    source_counts = {table: len(records) for table, records in data.items()}
    report = dict(snapshot=str(SNAPSHOTS[-1]), snapshots=list(map(str, SNAPSHOTS)),
                  generated_at=datetime.now(timezone.utc).isoformat(),
                  payload_sha256=hashlib.sha256(payload.read_bytes()).hexdigest(),
                  summary=summary, source_rows=source_counts, local_ms=timings, rows=rows)
    (output / 'recette.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (output / 'synthese.json').write_text(json.dumps({key: value for key, value in report.items() if key != 'rows'},
                                                     indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    with (output / 'recette.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(rows[0]), delimiter=';', lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    return report


def run(sources: Path, target: Path, scripts: Path, reports: Path, duplicate: bool = False) -> dict:
    rows = source.read(sources)
    start = perf_counter()
    prepared = clean(rows)
    actual = [row for snap in SNAPSHOTS for row in aggregate(prepared, snap, duplicate_payment=duplicate)]
    transform_ms = round((perf_counter() - start) * 1000, 3)
    start = perf_counter()
    expected = reference(rows, SNAPSHOTS)
    reference_ms = round((perf_counter() - start) * 1000, 3)
    payload = native.export(actual, target, scripts)
    native.export_legacy_reference(expected, scripts / 'source_qlikview_reference.qvs')
    # Vérification sur le véritable fichier importable, indépendamment de l'objet mémoire.
    return make_report(reports, payload, rows, expected, read_native(payload),
                       dict(transformation_python=transform_ms, reference_sqlite=reference_ms))


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regenerate', action='store_true', help='Reconstruire les sources fictives déterministes')
    parser.add_argument('--fault', choices=['double-payment'], help='Générer une recette rouge dans .sandbox/')
    parser.add_argument('--out', type=Path, help='Dossier isolé pour les artefacts et rapports générés')
    options = parser.parse_args(argv)
    out = options.out or (ROOT / '.sandbox' / 'doublons' if options.fault else ROOT)
    source_dir = ROOT / 'data' / 'entrees'
    if options.regenerate or not (source_dir / 'contrats.csv').exists():
        source.write(source_dir, source.build())
    result = run(source_dir, out / 'data' / 'qlik', out / 'qlik', out / 'reports', bool(options.fault))
    summary = result['summary']
    print(f"Recette: {summary['passed']} sur {summary['tested']} contrôles conformes. "
          f"{summary['failed']} écart(s), {summary['export_rows']} lignes, {summary['scenarios']} sélections.")
    if summary['failed']:
        for row in (item for item in result['rows'] if item['status'] == 'FAIL'):
            print(f"Premier écart: {row['scenario']} / {row['metric']} : {row['actual']} au lieu de {row['expected']}")
            break
    raise SystemExit(1 if summary['failed'] else 0)


if __name__ == '__main__':
    main()
