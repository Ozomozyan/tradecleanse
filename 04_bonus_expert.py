# ============================================================
# TRADECLEANSE — NOTEBOOK 04 : Bonus Expert
# DCLE821 — QuantAxis Capital
# Etudiant(s) : ___________________________________
# Date        : ___________________________________
# ============================================================
#
# Ce notebook contient 3 bonus independants.
# Chaque bonus vaut +1 point au-dela de 20.
# Lisez attentivement chaque consigne avant de coder.
# ============================================================

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import warnings
warnings.filterwarnings('ignore')

df_raw   = pd.read_csv('data/tradecleanse_raw.csv',   low_memory=False)
df_clean = pd.read_csv('data/tradecleanse_clean.csv', low_memory=False)
df_clean['trade_date'] = pd.to_datetime(df_clean['trade_date'], errors='coerce')

# ============================================================
# BONUS 1 — Detection de Wash Trading (+1 pt)
# ============================================================
#
# Le wash trading est une forme de manipulation de marche consistant
# a acheter et vendre le meme instrument a soi-meme pour gonfler
# artificiellement les volumes.
#
# Contexte reglementaire : interdit par l'article 12 du Reglement
# europeen MAR (Market Abuse Regulation).
#
# TACHE :
# Detectez dans le dataset les paires de transactions suspectes
# repondant aux criteres suivants SIMULTANEMENT :
#   - Meme ISIN (meme instrument)
#   - Meme trader (trader_id_hash)
#   - Meme date de trade
#   - Quantites quasi-identiques (ecart < 5%)
#   - Prix quasi-identiques (ecart < 0.1%)
#
# LIVRABLE :
#   - Un DataFrame "wt_suspects" listant toutes les paires detectees
#     avec : trade_id_1, trade_id_2, isin, trader_hash,
#            trade_date, delta_price_%, delta_qty_%
#   - Un court commentaire expliquant pourquoi ces criteres
#     caracterisent un wash trading
#   - Sauvegarde dans wash_trading_suspects.csv
#
# ATTENTION : vous travaillez sur df_clean (trader_id est pseudonymise).

# --- Votre code ici ---


# ============================================================
# BONUS 2 — Data Drift Monitoring (+1 pt)
# ============================================================
#
# Le data drift designe le phenomene par lequel la distribution
# statistique des donnees evolue dans le temps, rendant un modele
# ML entraine sur des donnees passees moins performant sur des
# donnees recentes.
#
# En finance : un changement de regime de volatilite (ex: crise),
# une variation de politique monetaire ou un choc de marche peuvent
# provoquer un drift significatif.
#
# TACHE :
# Divisez le dataset en deux periodes :
#   - Periode 1 (early) : premiers 90 jours
#   - Periode 2 (late)  : derniers 90 jours
#
# Pour chaque variable numerique cle (price, volatility_30d,
# notional_eur, volume_j, country_risk) :
#   1. Appliquez le test de Kolmogorov-Smirnov (scipy.stats.ks_2samp)
#   2. Si p-value < 0.05 : flaguer comme "drift detecte"
#   3. Produisez un graphique avec les distributions early vs late
#      pour chaque variable
#
# LIVRABLE :
#   - Un tableau recapitulatif : variable | KS stat | p-value | drift O/N
#   - Le graphique sauvegarde dans 04_drift_monitor.png
#   - drift_report.csv
#
# LIBRAIRIE : from scipy.stats import ks_2samp

# --- Votre code ici ---


# ============================================================
# BONUS 3 — Impact du nettoyage sur le modele ML (+1 pt)
# ============================================================
#
# L'argument ultime pour justifier le data cleansing aupres
# d'un Risk Officer ou d'un CTO est de montrer QUANTITATIVEMENT
# que le nettoyage ameliore les performances du modele.
#
# TACHE :
# Entrainez un modele Random Forest pour predire default_flag.
# Faites-le UNE FOIS sur df_raw et UNE FOIS sur df_clean.
# Comparez les metriques sur le jeu de test.
#
# Colonnes features a utiliser (disponibles dans les deux datasets) :
#   price, quantity, bid, ask, mid_price,
#   volume_j, volatility_30d, country_risk
#
# Etapes :
#   1. Preparez X et y pour chaque dataset
#      (gerer les NaN restants avec fillna ou imputation simple)
#   2. Split train/test 80/20 avec stratify=y et random_state=42
#   3. Entrainement : RandomForestClassifier(n_estimators=150,
#                     max_depth=6, random_state=42)
#   4. Metriques : AUC-ROC, precision, rappel, F1 sur la classe 1
#   5. Tracez les deux courbes ROC sur le meme graphique
#
# LIVRABLE :
#   - Tableau comparatif : Dataset | AUC-ROC | Precision | Rappel | F1
#   - Graphique 04_roc_comparison.png
#   - model_comparison.csv
#   - 3-5 phrases analysant le resultat :
#     * Le nettoyage ameliore-t-il le modele ? De combien ?
#     * Si le gain est faible, quelle en est la raison probable ?
#     * Que faudrait-il faire pour ameliorer davantage ?
#
# LIBRAIRIES : sklearn.ensemble, sklearn.metrics, sklearn.model_selection

# --- Votre code ici ---
