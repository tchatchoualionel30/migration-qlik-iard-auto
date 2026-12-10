"""Transformation cible du pipeline, validations et agrégation des sources."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from itertools import product

from model import AMOUNT_FIELDS, CAISSES, DATE_FIELDS, END, GARANTIES, KEYS, METRICS, START, months


def clean(data: dict) -> dict:
    """Dédoublonne les relectures strictement identiques et rejette les versions concurrentes."""
    clean_data = {}
    for table, records in data.items():
        unique = {}
        for raw in records:
            row = raw.copy()
            for name in DATE_FIELDS[table]:
                row[name] = date.fromisoformat(str(row[name])) if row[name] else None
            amount = AMOUNT_FIELDS[table]
            row[amount] = int(row[amount])
            if row[amount] < 0 or row['saisi_le'] is None:
                raise ValueError(f'Version incomplète ou montant négatif dans {table}')
            fields = DATE_FIELDS[table]
            required = [name for name in fields if name != 'date_cloture']
            if any(row[name] is None for name in required) or not row[KEYS[table]]:
                raise ValueError(f'Champ obligatoire absent dans {table}')
            key = row[KEYS[table]], row['saisi_le']
            if key in unique and unique[key] != row:
                raise ValueError(f'Versions contradictoires dans {table} pour {key[0]}')
            unique[key] = row
        clean_data[table] = list(unique.values())
    return clean_data


def latest(records: list[dict], key: str, as_of: date) -> dict:
    versions = {}
    for row in records:
        if row['saisi_le'] <= as_of:
            previous = versions.get(row[key])
            if previous is None or previous['saisi_le'] < row['saisi_le']:
                versions[row[key]] = row
    return versions


def aggregate(data: dict, as_of: date, *, duplicate_payment: bool = False) -> list[dict]:
    """As of contraint les versions. Les flux sont ramenés au grain avant rapprochement."""
    base = {(begin.isoformat()[:7], caisse, garantie): dict.fromkeys(METRICS, 0)
            for (begin, _), caisse, garantie in product(months(), CAISSES, GARANTIES)}
    by_policy = defaultdict(list)
    for row in latest(data['contrats'], 'intervalle', as_of).values():
        if row['caisse'] not in CAISSES or row['garantie'] not in GARANTIES or not row['du'] < row['au']:
            raise ValueError(f"Intervalle invalide {row['intervalle']}")
        by_policy[row['police']].append(row)
        for begin, end in months():
            overlap = (min(end, row['au'], date.fromordinal(as_of.toordinal() + 1)) - max(begin, row['du'])).days
            if overlap <= 0:
                continue
            target = base[begin.isoformat()[:7], row['caisse'], row['garantie']]
            target['JoursCouverts'] += overlap
            target['PrimeAcquiseCentimes'] += (row['prime_annuelle'] * overlap + 182) // 365
    for police, rows in by_policy.items():
        ordered = sorted(rows, key=lambda row: row['du'])
        if any(previous['au'] > following['du'] for previous, following in zip(ordered, ordered[1:])):
            raise ValueError(f'Périodes de couverture superposées pour {police}')

    claims = latest(data['sinistres'], 'sinistre', as_of)
    ledger = defaultdict(list)
    for pay in latest(data['reglements'], 'reglement', as_of).values():
        if pay['sinistre'] not in claims or pay['date_reglement'] > pay['saisi_le']:
            raise ValueError(f"Règlement orphelin ou date incohérente {pay['reglement']}")
        if pay['date_reglement'] < claims[pay['sinistre']]['date_declaration']:
            raise ValueError(f"Règlement antérieur à la déclaration {pay['reglement']}")
        ledger[pay['sinistre']].append(pay['montant'])

    for claim in claims.values():
        occured, declared = claim['date_survenance'], claim['date_declaration']
        closed = claim['date_cloture']
        if not occured <= declared <= claim['saisi_le'] or (closed and not declared <= closed <= claim['saisi_le']):
            raise ValueError(f"Dates de sinistre incohérentes {claim['sinistre']}")
        if not START <= occured < END:
            continue
        coverage = [row for row in by_policy[claim['police']] if row['du'] <= occured < row['au']]
        if len(coverage) != 1:
            raise ValueError(f"Couverture absente ou plurielle pour {claim['sinistre']}")
        row = coverage[0]
        target = base[occured.isoformat()[:7], row['caisse'], row['garantie']]
        settled = ledger[claim['sinistre']]
        paid = sum(settled)
        if duplicate_payment and len(settled) > 1:
            # Défaut de recette reproductible : un flux est multiplié par le fan-out de la jointure.
            paid *= len(settled)
        target['Sinistres'] += 1
        target['PaiementsCentimes'] += paid
        target['ProvisionCentimes'] += claim['provision']
        target['ChargesCentimes'] += paid + claim['provision']
        if closed:
            target['SinistresClos'] += 1
            target['DelaiClotureJours'] += (closed - declared).days
        else:
            target['SinistresOuverts'] += 1

    return [dict(Arrete=as_of.isoformat(), Mois=month, Caisse=caisse, Garantie=guarantee, **values)
            for (month, caisse, guarantee), values in sorted(base.items())]
