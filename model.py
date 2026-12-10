"""Contrat du modèle de données, grain et règles monétaires de la migration."""

from datetime import date


START = date(2025, 1, 1)
END = date(2026, 1, 1)
SNAPSHOTS = (date(2025, 12, 31), date(2026, 1, 31))
CAISSES = ('Caisse Nord', 'Caisse Centre', 'Caisse Littoral')
GARANTIES = ('Responsabilité civile', 'Dommages', 'Bris de glace')
DIMENSIONS = ('Arrete', 'Mois', 'Caisse', 'Garantie')
METRICS = (
    'JoursCouverts', 'PrimeAcquiseCentimes', 'Sinistres', 'PaiementsCentimes',
    'ProvisionCentimes', 'ChargesCentimes', 'SinistresClos', 'DelaiClotureJours', 'SinistresOuverts',
)
OUTPUT_FIELDS = (*DIMENSIONS, *METRICS)
KEYS = {'contrats': 'intervalle', 'sinistres': 'sinistre', 'reglements': 'reglement'}
AMOUNT_FIELDS = {'contrats': 'prime_annuelle', 'sinistres': 'provision', 'reglements': 'montant'}
DATE_FIELDS = {
    'contrats': ('du', 'au', 'saisi_le'),
    'sinistres': ('date_survenance', 'date_declaration', 'date_cloture', 'saisi_le'),
    'reglements': ('date_reglement', 'saisi_le'),
}


def months():
    for m in range(1, 13):
        yield date(2025, m, 1), date(2025, m + 1, 1) if m < 12 else END
