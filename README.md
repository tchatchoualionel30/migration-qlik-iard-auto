# Migration Qlik IARD Auto

Ce démonstrateur de candidature met en scène la reprise d’une application de pilotage automobile. Il prépare les sources d’assurance, reconstitue deux arrêtés, produit une application à charger dans Qlik Sense et automatise la comparaison avec un référentiel SQL indépendant. Les caisses, contrats, sinistres et montants sont fictifs.

[App Qlik Sense QVF](qlik/portefeuille-iard-auto.qvf) · [Guide PDF](docs/guide.pdf) · [Cahier de recette Excel](docs/cahier-recette.xlsx) · [Parcours QlikView et Qlik Sense](qlik/README.md) · [Synthèse de recette](reports/synthese.json)

![Contrôle de deux indicateurs dans Qlik Sense](captures/01-qlik-sense.png)

Le dispositif s’inspire des missions de migration de tableaux de bord IARD et de coordination avec les caisses régionales. Le rapport public de Groupama Assurances Mutuelles documente l’usage d’indicateurs de sinistres et de primes acquises. [Rapport Groupama Assurances Mutuelles](https://www.groupama.com/app/uploads/2026/04/SFCR_2025_Groupama-Assurances-Mutuelles.pdf#page=15)

## Démarrer en local

Python 3.11 ou supérieur. La recette et le retour arrière simulé fonctionnent avec la bibliothèque standard.

```bash
python pipeline.py --regenerate
python -m unittest discover -s tests -v
python demo_bascule.py
```

1. Copier `qlik/charger_inline.qvs` dans l’éditeur de chargement d’une application Qlik Sense, ou charger `data/qlik/kpis_iard.csv` dans DataFiles et utiliser `qlik/charger_csv.qvs`.
2. Créer les mesures maîtres à partir de `qlik/mesures.json`. Ajouter les filtres `Arrete`, `Mois`, `Caisse` et `Garantie`. Sélectionner l’arrêté `2026-01-31`.
3. Vérifier 216 lignes dans le modèle sur l’ensemble des deux arrêtés. Sur l’arrêté de janvier, vérifier **354 sinistres**, **676 394,35 € de primes acquises**, **667 306,94 € de charge observée** et **91 dossiers ouverts**.

Les mesures expriment un état à une date donnée. Activer un arrêté à la fois. Les données détaillées et les mesures de deux arrêtés ne s’additionnent pas.

Le QVF contient les données fictives chargées et la feuille testée dans Qlik Cloud. Les valeurs 354 et 91 ont été vérifiées dans la feuille. Pour recharger le QVF dans un autre espace, rétablir la connexion CSV ou remplacer le script par `charger_inline.qvs`.

## Modèle de données

| Source fictive | Grain | Traitement |
|---|---|---|
| `contrats.csv` | Version d’un intervalle de couverture | Prorata journalier de la prime annuelle par mois, centimes entiers et intervalles semi-ouverts |
| `sinistres.csv` | Version d’un dossier de sinistre | État disponible à l’arrêté, date de survenance, clôture, provision dossier |
| `reglements.csv` | Version d’un règlement | Déduplication du rejeu, correction connue à l’arrêté, consolidation par sinistre avant rapprochement |

`engine.py` transforme les lignes pour la cible. `reference.sql` reconstruit indépendamment les mêmes résultats à partir des entrées brutes dans une base SQLite en mémoire. La recette vérifie le **fichier CSV qui sera importé**, au grain `arrêté × mois de survenance × caisse × garantie`.

### Règles des indicateurs

- **Exposition véhicule-années** = jours couverts / 365. Un contrat fictif correspond à un véhicule et une garantie.
- **Sinistres déclarés** = dossiers survenus en 2025 et connus à l’arrêté de valorisation.
- **Charge observée** = règlements connus à l’arrêté + provisions dossier de la dernière version connue. Les sinistres non déclarés, les frais et la réassurance sont en dehors du périmètre pédagogique.
- **Ratio S/P observé** = charge observée / primes acquises. Les blocs de synthèse calculent le rapport après agrégation. Le CSV de recette exprime ce ratio en millionièmes.
- **Délai moyen de clôture** = jours entre déclaration et clôture / nombre de dossiers clôturés, avec poids implicite par dossier. Les rapports et fréquences à dénominateur nul sont absents.

La déclaration `SIN-DEMO` arrive en décembre. Les deux règlements valent 650 € à l’arrêté initial, dont un enregistrement exact rejoué qui n’a aucune incidence. Une correction comptabilisée en janvier passe ce total à 700 €. Le dossier, provisionné à 900 € au 31 décembre, est clos le 11 janvier. La recette vérifie ces événements séparément de la parité agrégée.

## Recette et mise en service

La recette locale comprend **2 427 comparaisons**. Elle contrôle toutes les cellules numériques, la structure de l’export et 40 sélections dont des combinaisons arrêté, mois, caisse et garantie. [Résultats détaillés](reports/recette.csv)

```bash
python pipeline.py --fault double-payment
```

L’option déclenche un défaut de jointure isolé dans `.sandbox/doublons/`. La recette détecte **280 écarts** et renvoie le code 1. Par exemple, pour **janvier 2025, Caisse Centre, Dommages** à l’arrêté du 31/12/2025, les règlements passent à 5 313,28 € au lieu des 2 689,07 € attendus. La version saine à la racine reste disponible.

```bash
python release_gate.py assess --expected-snapshot 2026-01-31
python release_gate.py assess --expected-snapshot 2026-01-31 \
  --report .sandbox/doublons/reports/recette.json --payload .sandbox/doublons/data/qlik/kpis_iard.csv
python demo_bascule.py
```

Le simulateur associe la décision à l’empreinte SHA-256 du CSV, à la date d’arrêté et à une recette fraîche. Une version en anomalie conserve le pointeur sur la version validée. La resoumission après correction est suivie d’un retour à la version précédente, contrôlé à partir de ses empreintes. [Preuve de bascule simulée](reports/bascule-simulee.json)

## Migration Qlik et exploitation

Le [parcours de migration](qlik/README.md) couvre la création d’un document de référence QlikView, le convertisseur QV2QS, les correspondances des objets, la cible Qlik Sense, le chargement direct des données QVD, les habilitations par caisse et les vérifications d’exploitation. La simulation `release_gate.py` gère des versions de fichiers locales. La conversion binaire avec QV2QS, les tests d’habilitation multi-profils et la mise en production restent à exécuter.

Le [benchmark local](reports/performance-locale.json) compare le temps de préparation Python et la référence SQLite sur 15 répétitions alternées à données identiques. Il conserve la parité sur chaque exécution. Le protocole Qlik distingue rechargement, ouverture et rendu à froid et à chaud et fixe le moteur et le profil d’accès. Les temps Python et SQLite ne mesurent pas la différence entre QlikView et Qlik Sense.
