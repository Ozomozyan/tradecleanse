# Data Dictionnaire - TradeCleanse / QuantAxis Capital

Livrable 1 - Audit. Construit avant toute etape de nettoyage, en suivant le template EPSI DCLE821 (Etape 0).

| Nom | Type | Valeurs valides | Nullable | Contraintes | Source | Responsable |
|---|---|---|---|---|---|---|
| `trade_id` | STRING(20) | TRDxxxxxxx (alphanumerique) | Non | PRIMARY KEY - unique dans tout le dataset | Murex | Trade Support |
| `counterparty_id` | STRING(10) | CPxxx | Non | FK -> table contreparties Refinitiv | Murex | Trade Support |
| `counterparty_name` | STRING | Libre - PII indirecte | Non | A pseudonymiser avant toute analyse ou modelisation (RGPD Art.5 minimisation) | Refinitiv | DPO QuantAxis |
| `isin` | STRING(12) | ^[A-Z]{2}[A-Z0-9]{9}[0-9]$ | Non | 12 caracteres - standard ISO 6166 | Bloomberg | Market Data |
| `trade_date` | DATE | 2024-01-02 -> 2024-07-01 | Non | Doit etre un jour ouvre | Murex | Trade Support |
| `settlement_date` | DATE | >= trade_date (T+2 actions) | Non | Regle T+2 : settlement_date >= trade_date | Murex | Back Office |
| `asset_class` | CATEGORY | {equity, bond, derivative, fx} | Non | Referentiel normalise - sensible a la casse | Murex | Trade Support |
| `notional_eur` | FLOAT | > 0 (sauf short documente) | Non | Positif strict ; negatif = position short flaggee | Murex | Middle Office |
| `price` | FLOAT | in [bid*0.995, ask*1.005] | Non | Prix d'execution - doit rester dans la fourchette bid/ask | Murex | Trade Support |
| `quantity` | INTEGER | > 0 | Non | Nombre d'instruments traites | Murex | Trade Support |
| `bid` | FLOAT | > 0 et < ask | Non | Prix acheteur au moment du trade | Bloomberg | Market Data |
| `ask` | FLOAT | > bid | Non | Prix vendeur au moment du trade | Bloomberg | Market Data |
| `mid_price` | FLOAT | = (bid + ask) / 2 (tol 0.1%) | Non | Calcule - doit etre coherent avec bid/ask | Bloomberg | Market Data |
| `volume_j` | INTEGER | >= 0 | Non | Volume journalier total de l'instrument | Bloomberg | Market Data |
| `volatility_30d` | FLOAT | in [0.1, 200] % | Oui | Vol historique 30j ; 0 est interdit (sentinelle connue) | Bloomberg | Market Data |
| `credit_rating` | CATEGORY | {AAA, AA, A, BBB, BB, B, CCC, D} | Oui | Un emetteur AAA/AA/A ne peut pas avoir default_flag=1 | Refinitiv | Credit Risk |
| `default_flag` | INTEGER | {0, 1} | Non | Cible du modele de scoring - integrite critique BCBS 239 | Murex (source de verite) / Refinitiv (fallback) | Credit Risk |
| `sector` | STRING | 8 secteurs GICS | Non | Classification sectorielle standard | Refinitiv | Research |
| `country_risk` | FLOAT | in [0, 100] | Oui | Score risque pays Refinitiv ; 99999 = sentinelle export | Refinitiv | Country Risk |
| `trader_id` | STRING(10) | TRxxx | Non | PII interne - a pseudonymiser avant toute analyse ou modelisation (RGPD) | Murex | DPO QuantAxis |
