WITH RECURSIVE
  calendrier(debut) AS (
    VALUES('2025-01-01') UNION ALL SELECT date(debut, '+1 month') FROM calendrier WHERE debut < '2025-12-01'
  ),
  versions_contrat AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY intervalle ORDER BY saisi_le DESC) AS position
    FROM (SELECT DISTINCT * FROM contrats WHERE saisi_le <= :arrete)
  ),
  en_vigueur AS (SELECT * FROM versions_contrat WHERE position=1),
  exposition_detail AS (
    SELECT substr(m.debut, 1, 7) AS mois, c.caisse, c.garantie, c.prime_annuelle,
           MAX(0, CAST(julianday(MIN(date(m.debut, '+1 month'), c.au, date(:arrete, '+1 day')))
                         - julianday(MAX(m.debut, c.du)) AS INTEGER)) AS jours
    FROM calendrier AS m JOIN en_vigueur AS c ON c.du < date(m.debut, '+1 month') AND c.au > m.debut
  ),
  expositions AS (
    SELECT mois, caisse, garantie, SUM(jours) AS jours,
           SUM((prime_annuelle * jours + 182) / 365) AS primes
    FROM exposition_detail GROUP BY mois, caisse, garantie
  ),
  versions_sinistre AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY sinistre ORDER BY saisi_le DESC) AS position
    FROM (SELECT DISTINCT * FROM sinistres WHERE saisi_le <= :arrete)
  ),
  versions_reglement AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY reglement ORDER BY saisi_le DESC) AS position
    FROM (SELECT DISTINCT * FROM reglements WHERE saisi_le <= :arrete AND date_reglement <= :arrete)
  ),
  comptes_de_reglements AS (
    SELECT sinistre, SUM(montant) AS verse FROM versions_reglement WHERE position=1 GROUP BY sinistre
  ),
  sinistres_agreges AS (
    SELECT substr(s.date_survenance, 1, 7) AS mois, c.caisse, c.garantie, COUNT(*) AS annonces,
           SUM(COALESCE(p.verse, 0)) AS regles, SUM(s.provision) AS provision,
           COUNT(NULLIF(s.date_cloture, '')) AS dossiers_clos,
           CAST(SUM(COALESCE(julianday(NULLIF(s.date_cloture, '')) - julianday(s.date_declaration), 0)) AS INTEGER) AS jours_cloture
    FROM versions_sinistre AS s
    JOIN en_vigueur AS c ON c.police=s.police AND s.date_survenance >= c.du AND s.date_survenance < c.au
    LEFT JOIN comptes_de_reglements AS p ON p.sinistre=s.sinistre
    WHERE s.position=1 AND s.date_survenance BETWEEN '2025-01-01' AND '2025-12-31'
    GROUP BY mois, c.caisse, c.garantie
  ),
  grille AS (
    SELECT substr(calendrier.debut, 1, 7) AS mois, caisses.caisse, garanties.garantie
    FROM calendrier CROSS JOIN caisses CROSS JOIN garanties
  )
SELECT :arrete AS Arrete, g.mois AS Mois, g.caisse AS Caisse, g.garantie AS Garantie,
       COALESCE(e.jours, 0) AS JoursCouverts, COALESCE(e.primes, 0) AS PrimeAcquiseCentimes,
       COALESCE(s.annonces, 0) AS Sinistres, COALESCE(s.regles, 0) AS PaiementsCentimes,
       COALESCE(s.provision, 0) AS ProvisionCentimes,
       COALESCE(s.regles, 0) + COALESCE(s.provision, 0) AS ChargesCentimes,
       COALESCE(s.dossiers_clos, 0) AS SinistresClos, COALESCE(s.jours_cloture, 0) AS DelaiClotureJours,
       COALESCE(s.annonces, 0) - COALESCE(s.dossiers_clos, 0) AS SinistresOuverts
FROM grille AS g
LEFT JOIN expositions AS e USING (mois, caisse, garantie)
LEFT JOIN sinistres_agreges AS s USING (mois, caisse, garantie)
ORDER BY g.mois, g.caisse, g.garantie;
