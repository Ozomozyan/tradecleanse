# Note technique BCBS 239 — Pipeline de qualité des données TradeCleanse

**Destinataire :** Risk Officer — QuantAxis Capital  
**Émetteur :** Data Engineering  
**Objet :** Conformité du pipeline de préparation des données avant ré-entraînement du modèle de scoring de risque de contrepartie  
**Référentiel :** BCBS 239 — Principes 2, 3, 6 et traçabilité

---

## 1. Contexte

Le dataset `tradecleanse_raw.csv` consolide trois flux hétérogènes issus de Murex, Bloomberg et Refinitiv, couvrant 180 jours de données de marché, de transactions et d’informations crédit sur 47 contreparties. L’audit initial a mis en évidence plusieurs anomalies matérielles susceptibles d’altérer la qualité des données utilisées pour l’entraînement du modèle de scoring de risque de contrepartie : doublons sur `trade_id`, valeurs sentinelles, incohérences de marché sur `bid`, `ask` et `mid_price`, contradictions entre `credit_rating` et `default_flag`, ainsi que des variantes non normalisées d’`asset_class`.

Dans un contexte de gestion du risque, ces anomalies sont critiques. Si elles étaient propagées sans contrôle, elles pourraient fausser les expositions, contaminer les variables d’entrée du modèle et conduire à des décisions de risque non fiables. Le pipeline mis en place a précisément pour objectif de corriger ces anomalies, de documenter les traitements appliqués et d’en apporter une preuve formelle avant tout ré-entraînement. Au dernier run validé, le dataset certifié atteint un **Data Quality Score de 99,95 %** et la suite de validation Great Expectations passe **26 règles sur 26**.

## 2. Principe 2 — Exactitude et intégrité

Le pipeline renforce l’exactitude et l’intégrité des données de risque par l’application de règles métier explicites, cohérentes avec le fonctionnement attendu d’un environnement de marché.

Les valeurs sentinelles telles que `N/A`, `#N/A`, `-`, `99999` ou `0.0` sont remplacées par de véritables `NaN` dès l’ingestion. Cette étape évite que des codes techniques ou des valeurs de substitution soient interprétés comme des données valides. Les doublons sur `trade_id` sont ensuite supprimés selon une règle de conservation du dernier enregistrement pertinent, afin d’éviter tout double comptage d’exposition.

Le pipeline corrige également les incohérences structurelles incompatibles avec les règles de marché. Lorsqu’une `settlement_date` est antérieure à la `trade_date`, la date de règlement est recalculée selon une logique T+2. Lorsqu’un spread est inversé, les valeurs `bid` et `ask` sont remises dans le bon ordre. Le `mid_price` est recalculé à partir de la formule de référence `(bid + ask) / 2`, et les prix d’exécution hors bande de tolérance sont ramenés dans l’intervalle autorisé `[bid × 0,995 ; ask × 1,005]`. Les montants `notional_eur` négatifs sont traités selon une logique explicite de position courte via un drapeau dédié.

Enfin, les contradictions entre la notation de crédit et l’observation de défaut sont résolues selon une priorité métier claire : lorsqu’un `default_flag = 1` est observé, cette information prévaut sur une notation de type investment grade. Les lignes concernées sont requalifiées pour refléter la réalité du risque. Une ré-application finale des invariants de marché garantit que le dataset publié respecte l’ensemble des règles structurelles attendues.

## 3. Principe 3 — Complétude

La complétude des données n’est pas présumée, elle est mesurée, traitée et contrôlée de façon explicite.

Le profilage initial a permis d’identifier les colonnes affectées par des valeurs manquantes réelles ou masquées par des sentinelles. Après normalisation de ces sentinelles en `NaN`, une stratégie d’imputation différenciée a été appliquée selon la nature métier des variables. Par exemple, la volatilité a été imputée par médiane groupée selon des dimensions pertinentes, la notation de crédit a été traitée selon le contexte de contrepartie, et certaines dates manquantes ont été recalculées via une règle métier connue.

Lorsque l’imputation concernait une part significative d’une colonne, des indicateurs de type `*_was_missing` ont été ajoutés afin de conserver la mémoire de l’information imputée. Cette approche permet au modèle aval de distinguer une valeur observée d’une valeur reconstruite. En parallèle, un rapport de qualité avant/après a été généré, montrant une amélioration de la complétude globale du jeu de données.

La complétude est enfin verrouillée par des contrôles automatiques sur les colonnes obligatoires. Un seuil contractuel de **95 % minimum** est appliqué sur les champs critiques du dataset, et cette exigence est vérifiée à chaque exécution via la suite Great Expectations. La complétude devient ainsi un critère contrôlé et reproductible, et non une hypothèse implicite.

## 4. Principe 6 — Adaptabilité

Le dispositif mis en place est conçu comme un cadre réutilisable et extensible, capable d’évoluer avec les besoins du département Risk et l’arrivée de nouvelles sources.

L’ingestion est organisée par type de source avec des fonctions dédiées pour les formats CSV, SQL et JSON. Cette séparation permet d’ajouter un nouveau système de données sans remettre en cause les règles de nettoyage déjà établies. Le pipeline repose sur une classe `DataCleaner` structurée en étapes nommées et chaînées, ce qui permet d’introduire de nouveaux contrôles ou de modifier des règles existantes sans refondre l’ensemble du traitement.

Les règles métier sont centralisées et paramétrables, qu’il s’agisse du référentiel `asset_class`, des plages de validité sur `country_risk` ou des seuils utilisés pour la détection d’outliers. La validation est elle aussi extensible : ajouter un nouveau contrôle consiste à ajouter une expectation à la suite Great Expectations, laquelle sera automatiquement rejouée lors du prochain run.

Cette séparation claire entre ingestion, nettoyage, validation et reporting rend le pipeline adaptable aux évolutions du contexte réglementaire, aux besoins métier nouveaux et à l’intégration future de nouvelles sources de données.

## 5. Traçabilité et auditabilité

Le pipeline a été conçu pour être auditable de bout en bout.

Le fichier brut `tradecleanse_raw.csv` n’est jamais modifié. Tous les traitements sont effectués sur une copie de travail, ce qui garantit l’immuabilité de la donnée source. La traçabilité des colonnes est assurée par un dictionnaire de lineage qui rattache chaque champ à son système d’origine, et une colonne `sources` est conservée dans le dataset final pour matérialiser cette provenance.

Chaque étape d’exécution est journalisée dans un fichier horodaté, avec le nombre de lignes avant/après, les anomalies détectées et la stratégie appliquée. Un rapport de qualité structuré est généré pour comparer l’état initial et l’état final du dataset. Les colonnes identifiantes telles que `counterparty_name` et `trader_id` sont pseudonymisées par hash SHA-256 salé avant tout export vers l’entraînement, conformément aux exigences de minimisation et de protection des données.

La validation finale est formalisée par une suite Great Expectations exécutée via un checkpoint. Les résultats sont persistés, un rapport HTML Data Docs est généré, et un résumé machine est produit pour exploitation automatique. Enfin, l’ensemble des scripts, rapports et suites de validation est versionné dans Git, ce qui permet de reproduire un état donné du pipeline et de justifier chaque transformation a posteriori.

## 6. Conclusion

Le pipeline mis en place permet de corriger les anomalies identifiées sur le dataset consolidé en s’appuyant sur des règles métier explicites, de mesurer et renforcer la complétude, d’intégrer de nouveaux contrôles sans remise en cause de l’architecture, et de documenter chaque transformation de manière reproductible.

Au regard des principes 2, 3 et 6 du BCBS 239, ainsi que des exigences de traçabilité, le dispositif apporte un niveau de contrôle suffisant pour fiabiliser la donnée utilisée dans le cadre du ré-entraînement du modèle de scoring de risque de contrepartie. Le Risk Officer dispose ainsi d’un socle documenté et auditable pour autoriser l’usage du fichier `tradecleanse_clean.csv` dans le processus de modélisation.