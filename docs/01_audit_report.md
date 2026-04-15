# Rapport d'Audit Qualite des Donnees -- TradeCleanse
## QuantAxis Capital -- Livrable 1 (DCLE821)

**Date de l'audit :** 2026-04-15  
**Auditeur :** Data Engineer / Chef de Projet IA  
**Perimetre principal :** audit du dataset consolide `tradecleanse_raw.csv`. Verifications complementaires : coherence de collecte a partir de sources brutes Murex et simulations Bloomberg/Refinitiv.  
**Reference reglementaire :** BCBS 239 (P2, P3, P6) ; RGPD Art. 5 ; ISO/IEC 25012  

---

## 1. Synthese executive

L'audit du dataset `tradecleanse_raw.csv` (8950 lignes x 20 colonnes, periode 2024-01-02 -> 2024-07-01) identifie les **11 anomalies injectees attendues par le brief**, ainsi que **4 constats complementaires de qualite**. Le dataset n'est **pas utilisable en l'etat** pour entrainer un modele de scoring de risque de contrepartie.

**Note methodologique :** le brief annonce 8 742 observations, tandis que le fichier `tradecleanse_raw.csv` effectivement fourni contient 8 950 lignes. L'audit a donc ete realise sur le fichier livre, tel quel.

Les trois points les plus critiques :

1. **Contradiction credit_rating / default_flag** (97 lignes) -- des contreparties notees AAA/AA/A sont marquees en defaut. C'est exactement le pattern qui explique pourquoi le premier modele a sous-estime le risque sur des emetteurs ayant fait defaut six mois plus tard : la cible elle-meme est contaminee.
2. **Sentinelles non normalisees** sur `volatility_30d`, `credit_rating`, `country_risk` (~28% des lignes) -- ces valeurs ("N/A", "#N/A", "-", "0.0", "99999") passent silencieusement sous le radar d'`isnull()` et faussent les statistiques d'entrainement.
3. **Donnees obsoletes** -- l'export date du 2024-07-01, soit ~21 mois de retard sur l'audit (2026-04-15). Cette observation est traitee comme un constat complementaire de gouvernance, et non comme une des 11 anomalies injectees.

## 2. Perimetre et collecte multi-sources

**Perimetre principal de l'audit :** le dataset consolide `tradecleanse_raw.csv`.  
**Sources complementaires analysees a titre de tracabilite :** exports Murex CSV/SQL et simulations Bloomberg/Refinitiv, afin de verifier la coherence de la collecte multi-sources.

| Source | Format | Lignes | Colonnes contribuees |
|---|---|---|---|
| Murex (SQL) | `executescript` SQLite | 8950 | 10 |
| Murex (CSV) | `read_csv` parametre | 8950 | 10 |
| Bloomberg (CSV) | `StringIO` simule | 8950 | 7 |
| Refinitiv (JSON) | `json_normalize` | 47 | 5 |

**Controle de coherence inter-format Murex** : SQL vs CSV -- rows=True, keys=True, colonnes numeriques divergentes=0.  
**Consolidation de controle** : Murex <- Bloomberg (jointure `trade_id`) <- Refinitiv (jointure `counterparty_id`). Resultat 9350 lignes (les 200 doublons trade_id de l'anomalie A1 produisent une multiplication locale lors du merge avec Bloomberg, ce qui est attendu).

## 3. Data Dictionnaire

Le dictionnaire complet des 20 colonnes (Nom / Type / Valeurs valides / Nullable / Contraintes / Source / Responsable) est documente dans [`docs/data_dictionary.md`](data_dictionary.md).

Total : **20 colonnes** documentees, dont **2 colonnes pseudonymisees avant analyse** (`counterparty_name`, `trader_id`) et **1 cle primaire** (`trade_id`).

## 4. Profiling initial

### 4.1 Forme generale

- **Shape** : 8950 lignes x 20 colonnes
- **Periode couverte** : 2024-01-02 -> 2024-07-01 (~181 jours)
- **Contreparties uniques** : 47
- **Traders uniques (hash)** : 24
- **ISIN distincts** : 149
- **Doublons exacts trade_id** : 200

### 4.2 Taux de completude par colonne (ISO 25012 -- Completude)

| Colonne | NaN | % NaN |
|---|---|---|
| `credit_rating` | 1341 | 14.98 |
| `volatility_30d` | 1228 | 13.72 |
| `country_risk` | 24 | 0.27 |

**Completude globale (apres coercion sentinels)** : 98.55 %

### 4.3 Statistiques descriptives (colonnes numeriques)

```
       notional_eur     price   quantity       bid       ask  mid_price     volume_j  volatility_30d  default_flag  country_risk
count  8.950000e+03  8950.000   8950.000  8950.000  8950.000   8950.000     8950.000        7722.000      8950.000      8926.000
mean   3.383195e+06   137.607  25103.473   135.055   135.386    136.429  2495811.974          44.931         0.135        36.778
std    6.176136e+06   206.954  14302.452   199.747   200.305    202.436  1445374.275          23.155         0.342        19.447
min   -3.491747e+07     0.574    105.000     0.574     0.575      0.574    10079.000           5.010         0.000        -1.000
25%    5.004500e+04     1.478  12807.000     1.476     1.471      1.478  1233639.000          24.540         0.000        18.400
50%    8.866572e+05    48.401  25167.000    48.075    48.159     48.393  2497022.500          45.510         0.000        38.100
75%    3.542871e+06   112.977  37409.000   112.394   112.668    112.979  3774046.250          64.925         0.000        51.700
max    3.716779e+07  1771.043  49996.000   799.000   802.522   1181.605  4998970.000          84.990         1.000        76.400
```

### 4.4 Cardinalite des colonnes categorielles

| Colonne | Modalites distinctes |
|---|---|
| `asset_class` | 20 |
| `credit_rating` | 8 |
| `sector` | 8 |
| `counterparty_id` | 47 |
| `trader_id_hash` | 24 |
| `counterparty_name_hash` | 47 |

Note : `asset_class` devrait avoir 4 modalites (referentiel normalise) -- on en detecte **20**, signal d'une absence de normalisation a la source (anomalie A3).

### 4.5 Distribution `asset_class` (toutes variantes brutes)

| Variante | Occurrences |
|---|---|
| `fx` | 1533 |
| `equity` | 1510 |
| `bond` | 1407 |
| `derivative` | 1367 |
| `Foreign Exchange` | 212 |
| `Fixed Income` | 209 |
| `DERIV` | 206 |
| `EQ` | 204 |
| `BOND` | 202 |
| `Derivative` | 200 |
| `EQUITY` | 200 |
| `Equities` | 198 |
| `FOREX` | 197 |
| `OPT` | 193 |
| `Equity` | 191 |
| `Derivatives` | 190 |
| `Bond` | 187 |
| `FX` | 185 |
| `FI` | 183 |
| `Fx` | 176 |

### 4.6 Distribution `credit_rating`

| Rating | Occurrences |
|---|---|
| `BBB` | 2144 |
| `A` | 1642 |
| `NaN` | 1341 |
| `BB` | 1247 |
| `B` | 845 |
| `AA` | 659 |
| `CCC` | 594 |
| `D` | 311 |
| `AAA` | 167 |

### 4.7 Correlations bid / ask / mid_price / price

```
              bid     ask  mid_price   price
bid        1.0000  1.0000     0.9971  0.9860
ask        1.0000  1.0000     0.9971  0.9860
mid_price  0.9971  0.9971     1.0000  0.9829
price      0.9860  0.9860     0.9829  1.0000
```

Toutes les correlations sont superieures a 0.98. Les incoherences detectees (bid > ask, mid != (bid+ask)/2, price hors fourchette) ne ressortent **pas** en correlation lineaire -- elles sont noyees dans le bruit. Cette observation justifie une detection par regle metier explicite plutot qu'une detection statistique.

### 4.8 Equilibre de la cible `default_flag`

- Defaut (1) : **1207** lignes
- Sain  (0) : **7743** lignes
- Ratio : **6.42:1** (constat complementaire C2)

## 5. Anomalies detectees

Le brief attend l'identification des 11 anomalies injectees. L'audit identifie ces 11 anomalies, ainsi que 4 constats complementaires de qualite.

### 5.1 Anomalies requises par le brief (11)

| # | Anomalie requise | Lignes impactees |
|---|---|---|
| 1 | Doublons sur `trade_id` | 200 |
| 2 | Valeurs sentinelles | 2545 |
| 3 | Casse incoherente sur `asset_class` | 3133 |
| 4 | Valeurs manquantes sur `credit_rating` et `volatility_30d` | 2569 |
| 5 | `settlement_date < trade_date` | 81 |
| 6 | `bid > ask` | 121 |
| 7 | `mid_price` incoherent | 329 |
| 8 | `price` hors fourchette | 270 |
| 9 | `notional_eur` negatif | 42 |
| 10 | Contradiction `credit_rating` / `default_flag` | 97 |
| 11 | Outliers multivaries sur `price`, `volume_j`, `volatility_30d` | 155 |

### 5.2 Constats complementaires issus de l'audit

| ID | Constat complementaire | Detail |
|---|---|---|
| C1 | Erreur de type | Colonnes attendues numeriques mais arrivees en object (sentinelles string melangees avec les nombres) |
| C2 | Desequilibre de classes | Distribution 7743/1207 (ratio 6.42:1) - cible du modele de scoring fortement desequilibree |
| C3 | Actualite / fraicheur des donnees | Donnees datees du 2024-07-01 - audit du 2026-04-15 = 21 mois de retard. Art. 5 RGPD (donnees a jour) + BCBS 239 P3 (completude temporelle) |
| C4 | Ecart de volumetrie brief vs fichier livre | Brief=8 742 lignes, fichier fourni=8 950 lignes |

### 5.3 Observations complementaires de gouvernance

- Anciennete du jeu de donnees : derniere date de trade 2024-07-01 (audit 2026-04-15).
- Risque potentiel de derive temporelle des patterns de marche et de defaut.
- Recommandation : refresh des donnees avant usage en production.

### 5.4 Synthese par dimension qualite ISO/IEC 25012

| Dimension | Nb anomalies | Lignes impactees |
|---|---|---|
| Coherence | 3 | 299 |
| Completude | 2 | 5114 |
| Exactitude | 2 | 484 |
| Unicite | 1 | 200 |
| Validite | 3 | 3445 |

Les dimensions ISO 25012 sont couvertes sur les anomalies requises ; la dimension `Actualite` est suivie dans le constat complementaire C3.

## 6. Strategie de traitement des anomalies requises

Chaque decision est justifiee par une **regle metier**, pas seulement par un critere statistique (contrainte non negociable du brief).

| # | Colonne | Strategie | Justification metier |
|---|---|---|---|
| A1 | `trade_id` | drop_duplicates(subset="trade_id") en conservant la ligne la plus recente (max trade_date/settlement_date) | trade_id doit etre unique (cle primaire Murex) |
| A2 | `volatility_30d,credit_rating,country_risk` | pd.read_csv(na_values=[...]) des l'import ; sentinelles colonne-specifiques traitees apres | Sentinelles "N/A","#N/A","-","0.0","99999" utilisees comme marqueurs NaN |
| A3 | `asset_class` | Mapping referentiel (EQ/Equity/EQUITY -> equity, DERIV/OPT -> derivative, FOREX/FX -> fx, FI/Fixed Income -> bond) | asset_class doit appartenir a {equity, bond, derivative, fx} |
| A4 | `credit_rating,volatility_30d` | credit_rating: mode groupe counterparty_id + flag; volatility_30d: mediane groupee (asset_class, sector) + flag | Valeurs manquantes sur credit_rating et volatility_30d |
| A5 | `settlement_date` | Recalcul settlement_date = trade_date + 2 jours ouvres | T+2 : settlement_date >= trade_date (impossible de regler avant le trade) |
| A6 | `bid/ask` | Inversion (bid, ask) = (ask, bid) apres verification du spread | bid < ask sinon opportunite d'arbitrage (impossible) |
| A7 | `mid_price` | Recalcul mid_price = (bid + ask) / 2 apres correction bid/ask | mid_price = (bid + ask) / 2 par definition |
| A8 | `price` | Winsorisation sur [lo, hi] ; suppression si ecart > 5% avec log | Prix d'execution hors fourchette bid/ask +/-0.5% : operationnellement impossible |
| A9 | `notional_eur` | Suppression si aucun flag short ; sinon abs() + colonne is_short | notional_eur > 0 sauf position short explicitement flaggee |
| A10 | `credit_rating/default_flag` | Rebasculer credit_rating vers "D" (source = defaut observe) OU exclure de l'entrainement avec flag audit | Une contrepartie AAA/AA/A ne peut pas etre en defaut - contamine la cible |
| A11 | `price,volume_j,volatility_30d` | Isolation Forest (contamination=2%) + revue manuelle ; flag outlier_mv | Prix extreme sur instrument a faible volume - pattern suspect non detectable en univarie |

## 7. Strategie de traitement des constats complementaires

| ID | Constat | Strategie |
|---|---|---|
| C1 | Erreur de type | Coercion explicite pd.to_numeric(..., errors="coerce") apres remplacement des sentinelles colonne-specifiques |
| C2 | Desequilibre de classes | Stratification au split, class_weight="balanced" sur le modele, ou SMOTE controle ; metrique d'evaluation = AUC-ROC plutot qu'accuracy |
| C3 | Actualite / fraicheur des donnees | Demander un export rafraichi avant entrainement du modele de scoring ; sinon documenter la limite et restreindre la portee du modele a une fenetre historique |
| C4 | Ecart de volumetrie brief vs fichier livre | Documenter explicitement la volumetrie retenue dans le perimetre et la note methodologique |

## 8. Conclusion et next steps

Le dataset est **gravement contamine** -- aussi bien sur les features (sentinelles, prix hors fourchette, contradictions bid/ask) que sur la cible elle-meme (`default_flag` vs `credit_rating`). Tout entrainement de modele en l'etat reproduira l'incident initial (sous-estimation des defauts sur AAA/AA).

**Next steps** :

1. Executer le pipeline `02_cleaning_pipeline.py` -- 
   ce livrable consomme directement `01_anomalies_report.csv` comme catalogue de transformations.
2. Valider le dataset nettoye via `03_validation.py` (suite Great Expectations -- 12+ expectations).
3. Soumettre la note BCBS 239 au Risk Officer (livrable 4).
4. **Demande prioritaire au Data Engineering** : export rafraichi 2025-2026 avant tout entrainement productif (constat complementaire C3).

---

**Annexes** :

- [`data_dictionary.md`](data_dictionary.md) -- dictionnaire complet
- [`01_anomalies_report.csv`](../01_anomalies_report.csv) -- anomalies requises (A1-A11)
- [`01_constats_complementaires.csv`](../01_constats_complementaires.csv) -- constats complementaires (C1-C4)
- [`01_profiling_sweetviz.html`](01_profiling_sweetviz.html) -- rapport HTML auto-genere
- [`01_profiling_report.png`](../01_profiling_report.png) -- visualisations cles
