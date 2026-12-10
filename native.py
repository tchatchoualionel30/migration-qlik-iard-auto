"""Construit l'export Qlik Sense, auditable et importable sans connecteur."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from model import DIMENSIONS, METRICS, OUTPUT_FIELDS


ROOT = Path(__file__).resolve().parent
QVS_SETTINGS = """SET ThousandSep=' ';
SET DecimalSep='.';
SET MoneyThousandSep=' ';
SET MoneyDecimalSep='.';
SET DateFormat='YYYY-MM-DD';
"""
QVS_COLUMNS = ',\n    '.join([*(f'Text({name}) as {name}' for name in DIMENSIONS), *METRICS])


MEASURES = (
    ('Primes acquises (€)', 'Sum(PrimeAcquiseCentimes)/100'),
    ('Sinistres déclarés', 'Sum(Sinistres)'),
    ('Règlements (€)', 'Sum(PaiementsCentimes)/100'),
    ('Charge observée (€)', 'Sum(ChargesCentimes)/100'),
    ('Ratio S/P observé', 'If(Sum(PrimeAcquiseCentimes)>0, Sum(ChargesCentimes)/Sum(PrimeAcquiseCentimes))'),
    ('Fréquence pour 100 véhicules-années', 'If(Sum(JoursCouverts)>0, 100*365*Sum(Sinistres)/Sum(JoursCouverts))'),
    ('Dossiers ouverts', 'Sum(SinistresOuverts)'),
    ('Délai moyen de clôture (jours)', 'If(Sum(SinistresClos)>0, Sum(DelaiClotureJours)/Sum(SinistresClos))'),
)


def export(rows: list[dict], csv_dir: Path, script_dir: Path) -> Path:
    csv_dir.mkdir(parents=True, exist_ok=True)
    script_dir.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    csv_body = buffer.getvalue()
    target = csv_dir / 'kpis_iard.csv'
    target.write_text(csv_body, encoding='utf-8', newline='\n')
    load = f'{QVS_SETTINGS}\nKPI_IARD:\nLOAD\n    {QVS_COLUMNS}\n'
    inline = f'{load}INLINE [\n{csv_body}];\n'
    external = f'{load}FROM [lib://DataFiles/kpis_iard.csv] (txt, utf8, embedded labels, delimiter is \',\', msq);\n'
    (script_dir / 'charger_inline.qvs').write_text(inline, encoding='utf-8')
    (script_dir / 'charger_csv.qvs').write_text(external, encoding='utf-8')
    (script_dir / 'mesures.json').write_text(json.dumps([
        {'label': label, 'expression': f'If(Count(DISTINCT Arrete)=1, {formula})'} for label, formula in MEASURES
    ], indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return target


def export_legacy_reference(rows: list[dict], path: Path) -> None:
    load = f'{QVS_SETTINGS}\nIARD_REFERENCE:\nLOAD\n    {QVS_COLUMNS}\n'
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        stream.write('// Tableau de chiffres de référence calculés indépendamment dans SQLite.\n')
        stream.write(f'{load}INLINE [\n')
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
        stream.write('];\n')
