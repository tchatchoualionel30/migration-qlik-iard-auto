"""Sources fictives, positives et semées pour une migration IARD automobile."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from model import CAISSES, GARANTIES, START, END


HEADERS = {
    'contrats': ('intervalle', 'police', 'caisse', 'garantie', 'du', 'au', 'prime_annuelle', 'saisi_le'),
    'sinistres': ('sinistre', 'police', 'date_survenance', 'date_declaration', 'date_cloture', 'provision', 'saisi_le'),
    'reglements': ('reglement', 'sinistre', 'date_reglement', 'montant', 'saisi_le'),
}


def build(seed: int = 63750, policies: int = 1500) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    data: dict[str, list[dict]] = {name: [] for name in HEADERS}

    def add(table, *values):
        row = dict(zip(HEADERS[table], values, strict=True))
        data[table].append(row)
        return row

    for i in range(1, policies + 1):
        police = f'POL-{i:06}'
        caisse = CAISSES[i % len(CAISSES)]
        garantie = rng.choices(GARANTIES, [45, 37, 18])[0]
        du = START + timedelta(days=rng.randrange(-240, 280))
        au = du + timedelta(days=rng.choice([280, 365, 365, 480, 670]))
        annuel = rng.randrange(16000, 115000, 17)
        pivot = du + timedelta(days=(au - du).days // 2)
        periods = [(du, pivot, annuel), (pivot, au, annuel + 3650)] if i % 8 == 0 else [(du, au, annuel)]
        for n, (debut, fin, prime) in enumerate(periods, 1):
            key = f'{police}-{n}'
            add('contrats', key, police, caisse, garantie, debut, fin, prime, debut)
            if i % 24 == 0 and n == 1:
                add('contrats', key, police, caisse, garantie, debut, fin, prime + 7300, date(2026, 1, 15))

        begin, end = max(START, du), min(END, au)
        if begin >= end or rng.random() >= 0.21:
            continue
        incident = begin + timedelta(days=rng.randrange((end - begin).days))
        declared = incident + timedelta(days=rng.randrange(1, 15))
        sinistre = f'SIN-{i:06}'
        provision = rng.randrange(14000, 625000, 91)
        add('sinistres', sinistre, police, incident, declared, '', provision, declared)
        due = declared + timedelta(days=rng.randrange(9, 60))
        closed = due + timedelta(days=rng.randrange(2, 65)) if i % 7 != 0 else None
        first = add('reglements', f'REG-{i:06}-1', sinistre, due, provision // 3, due + timedelta(days=1))
        if i % 4 == 0:
            second = due + timedelta(days=17)
            add('reglements', f'REG-{i:06}-2', sinistre, second, provision // 8, second + timedelta(days=1))
        if i % 11 == 0:
            data['reglements'].append(first.copy())
        if i % 13 == 0:
            correction = due + timedelta(days=23)
            add('reglements', f'REG-{i:06}-1', sinistre, due, provision // 3 + 3125, correction)
        if closed:
            add('sinistres', sinistre, police, incident, declared, closed, 0, closed)

    # Cas ancré dont les résultats attendus sont calculables à la main.
    add('contrats', 'POL-DEMO-1', 'POL-DEMO', CAISSES[0], GARANTIES[1], START, END, 36500, START)
    add('sinistres', 'SIN-DEMO', 'POL-DEMO', date(2025, 12, 12), date(2025, 12, 13), '', 90000, date(2025, 12, 13))
    row = add('reglements', 'REG-DEMO-1', 'SIN-DEMO', date(2025, 12, 19), 40000, date(2025, 12, 20))
    data['reglements'].append(row.copy())
    add('reglements', 'REG-DEMO-2', 'SIN-DEMO', date(2025, 12, 24), 25000, date(2025, 12, 26))
    add('reglements', 'REG-DEMO-2', 'SIN-DEMO', date(2025, 12, 24), 30000, date(2026, 1, 8))
    add('sinistres', 'SIN-DEMO', 'POL-DEMO', date(2025, 12, 12), date(2025, 12, 13), date(2026, 1, 11), 0, date(2026, 1, 11))

    for rows in data.values():
        rng.shuffle(rows)
    return data


def write(directory: Path, data: dict[str, list[dict]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        with (directory / f'{name}.csv').open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=HEADERS[name], lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)


def read(directory: Path) -> dict[str, list[dict[str, str]]]:
    data = {}
    for name, header in HEADERS.items():
        with (directory / f'{name}.csv').open(encoding='utf-8', newline='') as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != header:
                raise ValueError(f'Colonnes inattendues dans {name}.csv')
            rows = list(reader)
            if any(None in row or None in row.values() for row in rows):
                raise ValueError(f'Ligne incomplète dans {name}.csv')
            data[name] = rows
    return data
