# Reprendre une application QlikView dans Qlik Sense

Le scénario est fictif et porte sur des sinistres automobiles de l’exercice de survenance 2025. Les deux états de valorisation sont le 31/12/2025 et le 31/01/2026. Si un seul état est disponible dans un environnement de recette, conserver la même date pour tous les exports et contrôles.

## Inventaire de reprise

| Objet historique | Cible Qlik Sense | Contrôle associé |
|---|---|---|
| Script de référence QlikView, table IARD_REFERENCE | Script de chargement, table KPI_IARD | Même grain arrêté / mois / caisse / garantie et mêmes centimes |
| Listbox mois de survenance, garantie et caisse | Volets de filtres et feuille d’analyse | Comportement des filtres simples et combinés |
| Variable d’arrêté | Filtre `Arrete` et favori partagé | Choisir un arrêté. Les mesures sont neutralisées si le contexte en contient plusieurs |
| Tableau croisé sinistres et règlements | Tableau analytique et indicateurs maîtres | Sommes pondérées, valeurs absentes, comparatif lignes / total |
| Formules localisées dans chaque objet | Mesures maîtres réutilisables | Périmètres, unités, agrégation des taux sur leurs numérateurs et dénominateurs |
| Conditions d’accès par caisse | Section Access sur la clé CAISSE_ACCES | Accès Nord, Centre, siège et identité absente de la table |
| Export Excel de contrôle mensuel | Feuille de détail exportable | Contrôler le contenu de l’export sous le compte qui le télécharge |

## Parcours QlikView avec un environnement autorisé

1. Depuis un document QlikView de laboratoire, charger `source_qlikview_reference.qvs`. Ce script est construit à partir de la requête SQL indépendante, en amont de la transformation cible. Créer une feuille de contrôle avec quatre listes (`Arrete`, `Mois`, `Caisse`, `Garantie`) et un tableau des mesures `qlik/mesures.json`. Sélectionner un arrêté, enregistrer une copie au format QlikView, puis conserver les exports de contrôle et l’inventaire d’origine.
2. Sur Windows, lancer [QV2QS](https://help.qlik.com/en-US/migration/Content/Qv2qsMigration/getting-started/how-conversion-works.htm) sur cette copie et demander la génération PRJ si nécessaire. Le mode **Local only** fournit structure et rapport d’évaluation. **Build to Qlik Cloud** requiert un tenant et les droits d’import et de construction. Le cas d’origine reste disponible pour la recette et pour le retour arrière.
3. Vérifier les expressions, les interactions et les objets indiqués dans le rapport. Refaire les objets concernés avec des mesures maîtres. Recharger la table de fait via `charger_csv.qvs` ou `charger_inline.qvs`, puis comparer les résultats aux exports d’origine sur les mêmes sélections.

Quand la création d’un document QlikView n’est pas accessible, le convertisseur propose un [exemple officiel](https://help.qlik.com/en-US/migration/Content/Qv2qsMigration/getting-started/example-projects.htm) pour exercer le parcours de conversion. La recette intégrée au dépôt compare le CSV IARD au référentiel SQL, et fournit les contrôles à répéter dans le tenant sur les objets de la cible. Un rapport de conversion local ne vaut pas exécution ou validation de l’application Qlik Sense.

## Cible et optimisation

- **Chargement de démonstration.** Copier `charger_inline.qvs` dans l’éditeur de chargement Qlik Cloud. Autre parcours, charger `data/qlik/kpis_iard.csv` dans DataFiles, puis lancer `charger_csv.qvs`. Après succès, vérifier 216 lignes et utiliser les mesures de `mesures.json`. Créer un favori sur `2026-01-31`.
- **Chaîne QVD.** Sur une copie de préparation, `entrepot_qvd.qvs` stocke une table nettoyée dans un QVD. Une application de consommation charge le QVD directement, sans transformation, en vérifiant le mode optimisé dans le journal. Centimes, normalisation des dates et contrôles sont appliqués en amont.
- **Mise à jour par état.** Recalculer entièrement la partition de l’arrêté affecté par une correction puis remplacer cette partition, conserver les autres et vérifier l’unicité des clés sur le stock complet. Éviter un append sans remplacement qui additionnerait deux éditions du même arrêté. La stratégie garde sa valeur si une date métier passée est corrigée tardivement.
- **Mesure comparable.** Relever les temps de rechargement, d’ouverture et d’affichage de la feuille avant et après. Conserver même application fonctionnelle, sélections, volume, profil, moteur et conditions de cache. Trois relevés à froid et un lot de mesures à chaud donnent une médiane et un p95 cohérents avec le protocole. Les mesures Python et SQLite publiées sont locales. [Évaluation Qlik](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Apps/app-performance-evaluation.htm)

## Recette fonctionnelle avant publication

1. Arrêté `2026-01-31`, aucun autre filtre. Vérifier 354 sinistres et 667 306,94 € de charge observée.
2. Filtrer « Caisse Nord » et « Dommages » sur décembre. Comparer les neuf mesures additives et les trois ratios du rapport à la sélection affichée. Effacer la sélection et retrouver le total attendu.
3. Passer à `2025-12-31`. Vérifier que les versions saisies en janvier n’affectent pas l’arrêté initial. Rétablir le favori de janvier et cliquer une autre caisse pour vérifier la réactivité.
4. Sur une copie privée et avec de vrais comptes de recette, adapter `section_access.exemple.qvs`. Tester un utilisateur caisse, un utilisateur siège, puis un utilisateur non référencé. Vérifier aussi les exports, les espaces d’accès et l’indisponibilité des CSV/QVD aux lecteurs. Le script de démonstration accessible sans authentification est uniquement fictif et n’active pas de réduction d’accès. [Section Access dans Qlik Cloud](https://help.qlik.com/en-US/cloud-services/Subsystems/Hub/Content/Sense_Hub/Scripting/Security/manage-security-with-section-access.htm)
5. Simuler une erreur de rechargement et une réconciliation rouge. Garder la version validée active. Après correction, publier une copie de recette, vérifier les rechargements planifiés et refaire un contrôle sous compte caisse avant de toucher la version consommée.

## Accompagnement et suivi

- **Avant ouverture.** Organiser une prise en main de 20 min avec une personne de l’équipe études et une personne d’une caisse. Rejouer une recherche réelle de leur quotidien avec la copie de démonstration. Expliquer le changement de filtre d’arrêté, l’emplacement des mesures et l’export. Recueillir un avis sur la correspondance avec l’ancien parcours.
- **Après ouverture.** Consigner les rechargements, leur durée, l’arrêté attendu et l’arrêté publié. Surveiller les premières exécutions, relancer les contrôles synthétiques et qualifier les incidents dans un journal. En cas d’écart bloquant, remettre en service la dernière version validée avec son fichier source vérifié, garder l’incident et son empreinte pour l’analyse de cause.
