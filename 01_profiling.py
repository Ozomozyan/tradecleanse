# ============================================================
# TRADECLEANSE - NOTEBOOK 01 : Audit & Profiling Initial
# DCLE821 - QuantAxis Capital
# ============================================================
# Livrable 1 du projet : Rapport d'audit.
# Suit le process du cours DCLE821 :
#   Etape 0 - Data dictionnaire
#   Etape 1 - Collecte multi-sources (CSV + SQL + JSON simule)
#   Etape 2 - Profiling initial
#   Etape 3 - Detection des 11 anomalies + mapping ISO 25012
#   Etape 6 - Visualisations + exports audit
# ============================================================

import json
import os
import sqlite3
import hashlib
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = 'data'
RAW_CSV = os.path.join(DATA_DIR, 'tradecleanse_raw.csv')
MUREX_CSV = os.path.join(DATA_DIR, 'murex_trades_export.csv')
MUREX_SQL = os.path.join(DATA_DIR, 'murex_trades_export.sql')

DOCS_DIR = 'docs'
os.makedirs(DOCS_DIR, exist_ok=True)
DATA_DICT_MD = os.path.join(DOCS_DIR, 'data_dictionary.md')
REPORT_PNG = '01_profiling_report.png'
ANOMALIES_CSV = '01_anomalies_report.csv'
CONSTATS_CSV = '01_constats_complementaires.csv'

# Sentinels (cours DCLE821 - Etape 5 : les plus dangereux sont ceux
# qui passent a travers isnull())
GLOBAL_SENTINELS = ['N/A', '#N/A', '-', 'NA', 'null', 'None', '']
COLUMN_SENTINELS = {
    'volatility_30d': ['0.0', '0'],   # 0 de vol n'existe pas sur un instrument cote
    'country_risk':   ['99999'],      # marqueur export Refinitiv
}

VALID_ASSET_CLASS = {'equity', 'bond', 'derivative', 'fx'}
VALID_RATING = {'AAA', 'AA', 'A', 'BBB', 'BB', 'B', 'CCC', 'D'}
SALT = 'tradecleanse_dcle821'


def pseudo(value):
  if pd.isna(value):
    return np.nan
  raw = f'{SALT}|{value}'
  return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]


# ============================================================
# CELLULE 0 - Data dictionnaire (Etape 0 du cours)
# ============================================================
# Le cours impose un data dictionnaire construit AVANT d'ecrire
# une ligne de code de nettoyage. Template EPSI :
#   Nom / Type / Valeurs valides / Nullable / Contraintes / Source / Responsable

DATA_DICTIONARY = [
    # nom, type, valeurs_valides, nullable, contraintes, source, responsable
    ('trade_id', 'STRING(20)', 'TRDxxxxxxx (alphanumerique)', False,
     'PRIMARY KEY - unique dans tout le dataset', 'Murex', 'Trade Support'),
    ('counterparty_id', 'STRING(10)', 'CPxxx', False,
     'FK -> table contreparties Refinitiv', 'Murex', 'Trade Support'),
    ('counterparty_name', 'STRING', 'Libre - PII indirecte', False,
      'A pseudonymiser avant toute analyse ou modelisation (RGPD Art.5 minimisation)',
     'Refinitiv', 'DPO QuantAxis'),
    ('isin', 'STRING(12)', r'^[A-Z]{2}[A-Z0-9]{9}[0-9]$', False,
     '12 caracteres - standard ISO 6166', 'Bloomberg', 'Market Data'),
    ('trade_date', 'DATE', '2024-01-02 -> 2024-07-01', False,
     'Doit etre un jour ouvre', 'Murex', 'Trade Support'),
    ('settlement_date', 'DATE', '>= trade_date (T+2 actions)', False,
     'Regle T+2 : settlement_date >= trade_date', 'Murex', 'Back Office'),
    ('asset_class', 'CATEGORY',
     '{equity, bond, derivative, fx}', False,
     'Referentiel normalise - sensible a la casse', 'Murex', 'Trade Support'),
    ('notional_eur', 'FLOAT', '> 0 (sauf short documente)', False,
     'Positif strict ; negatif = position short flaggee',
     'Murex', 'Middle Office'),
    ('price', 'FLOAT', 'in [bid*0.995, ask*1.005]', False,
     'Prix d\'execution - doit rester dans la fourchette bid/ask',
     'Murex', 'Trade Support'),
    ('quantity', 'INTEGER', '> 0', False,
     'Nombre d\'instruments traites', 'Murex', 'Trade Support'),
    ('bid', 'FLOAT', '> 0 et < ask', False,
     'Prix acheteur au moment du trade', 'Bloomberg', 'Market Data'),
    ('ask', 'FLOAT', '> bid', False,
     'Prix vendeur au moment du trade', 'Bloomberg', 'Market Data'),
    ('mid_price', 'FLOAT', '= (bid + ask) / 2 (tol 0.1%)', False,
     'Calcule - doit etre coherent avec bid/ask',
     'Bloomberg', 'Market Data'),
    ('volume_j', 'INTEGER', '>= 0', False,
     'Volume journalier total de l\'instrument',
     'Bloomberg', 'Market Data'),
    ('volatility_30d', 'FLOAT', 'in [0.1, 200] %', True,
     'Vol historique 30j ; 0 est interdit (sentinelle connue)',
     'Bloomberg', 'Market Data'),
    ('credit_rating', 'CATEGORY',
     '{AAA, AA, A, BBB, BB, B, CCC, D}', True,
     'Un emetteur AAA/AA/A ne peut pas avoir default_flag=1',
     'Refinitiv', 'Credit Risk'),
    ('default_flag', 'INTEGER', '{0, 1}', False,
     'Cible du modele de scoring - integrite critique BCBS 239',
     'Murex (source de verite) / Refinitiv (fallback)', 'Credit Risk'),
    ('sector', 'STRING', '8 secteurs GICS', False,
     'Classification sectorielle standard', 'Refinitiv', 'Research'),
    ('country_risk', 'FLOAT', 'in [0, 100]', True,
     'Score risque pays Refinitiv ; 99999 = sentinelle export',
     'Refinitiv', 'Country Risk'),
    ('trader_id', 'STRING(10)', 'TRxxx', False,
      'PII interne - a pseudonymiser avant toute analyse ou modelisation (RGPD)',
     'Murex', 'DPO QuantAxis'),
]

data_dict_df = pd.DataFrame(
    DATA_DICTIONARY,
    columns=['nom', 'type', 'valeurs_valides', 'nullable',
             'contraintes', 'source', 'responsable']
)


def write_data_dictionary_md(df, path):
    lines = [
        '# Data Dictionnaire - TradeCleanse / QuantAxis Capital',
        '',
        'Livrable 1 - Audit. Construit avant toute etape de nettoyage, '
        'en suivant le template EPSI DCLE821 (Etape 0).',
        '',
        '| Nom | Type | Valeurs valides | Nullable | Contraintes | '
        'Source | Responsable |',
        '|---|---|---|---|---|---|---|',
    ]
    for _, r in df.iterrows():
        nullable = 'Oui' if r['nullable'] else 'Non'
        lines.append(
            f"| `{r['nom']}` | {r['type']} | {r['valeurs_valides']} | "
            f"{nullable} | {r['contraintes']} | {r['source']} | "
            f"{r['responsable']} |"
        )
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


write_data_dictionary_md(data_dict_df, DATA_DICT_MD)

print('=' * 70)
print('CELLULE 0 - Data dictionnaire (Etape 0 du cours)')
print('=' * 70)
print(f'-> Ecrit : {DATA_DICT_MD}')
print(f'   ({len(data_dict_df)} colonnes documentees)')
print()


# ============================================================
# CELLULE 1 - Collecte multi-sources (Etape 1 du cours)
# ============================================================
# On lit reellement les sources disponibles, puis on consolide
# avec colonne source (cours : "indispensable pour tracer
# l'origine des doublons inter-systemes").

def load_murex_sql(path):
    """Charge l'export SQL Murex via sqlite3.executescript.
    Simule le chemin DBA -> Data Eng en production."""
    with open(path, 'r', encoding='utf-8') as f:
        script = f.read()
    con = sqlite3.connect(':memory:')
    con.executescript(script)
    df = pd.read_sql('SELECT * FROM trades', con)
    con.close()
    df['source'] = 'Murex-SQL'
    return df


def load_murex_csv(path):
    """Export CSV Murex - parametres d'import robustes
    (cours Etape 1 : ne jamais lire naivement)."""
    df = pd.read_csv(
        path,
        sep=',',
        encoding='utf-8',
        decimal='.',
        dtype={'trade_id': str, 'counterparty_id': str, 'trader_id': str},
        na_values=GLOBAL_SENTINELS,
    )
    df['source'] = 'Murex-CSV'
    return df


def simulate_bloomberg_export(df_raw):
    """Bloomberg n'est pas fourni en fichier separe. On extrait
    du raw les colonnes de marche et on serialise/deserialise
    en CSV pour reproduire la chaine reelle Bloomberg -> CSV -> pandas."""
    cols = ['trade_id', 'isin', 'bid', 'ask', 'mid_price',
            'volume_j', 'volatility_30d']
    buf = df_raw[cols].to_csv(index=False)
    from io import StringIO
    df = pd.read_csv(StringIO(buf), na_values=GLOBAL_SENTINELS,
                     dtype={'trade_id': str, 'isin': str})
    df['source'] = 'Bloomberg-CSV'
    return df


def simulate_refinitiv_json(df_raw):
    """Refinitiv = API JSON (cours Etape 1 : json_normalize).
    On construit un JSON imbrique {counterparty: {...}} comme une API
    reelle puis on l'aplatit."""
    ref_cols = ['counterparty_id', 'counterparty_name', 'credit_rating',
                'sector', 'country_risk']
    base = df_raw[ref_cols].drop_duplicates('counterparty_id')
    payload = []
    for _, r in base.iterrows():
        payload.append({
            'counterparty_id': r['counterparty_id'],
            'fundamentals': {
                'name': r['counterparty_name'],
                'credit_rating': r['credit_rating'],
                'sector': r['sector'],
                'country_risk': r['country_risk'],
            }
        })
    # Simule la reception API : serialisation + json_normalize
    raw_json = json.dumps(payload)
    df = pd.json_normalize(json.loads(raw_json))
    df.columns = ['counterparty_id', 'counterparty_name',
                  'credit_rating', 'sector', 'country_risk']
    df['source'] = 'Refinitiv-JSON'
    return df


# --- Lecture reelle
df_raw_consolide = pd.read_csv(RAW_CSV, na_values=GLOBAL_SENTINELS,
                               dtype={'trade_id': str,
                                      'counterparty_id': str,
                                      'trader_id': str,
                                      'isin': str})

df_murex_sql = load_murex_sql(MUREX_SQL)
df_murex_csv = load_murex_csv(MUREX_CSV)
df_bloomberg = simulate_bloomberg_export(df_raw_consolide)
df_refinitiv = simulate_refinitiv_json(df_raw_consolide)

print('=' * 70)
print('CELLULE 1 - Collecte multi-sources')
print('=' * 70)
print(f'Murex   (SQL executescript) : {df_murex_sql.shape} '
      f'cols={list(df_murex_sql.columns)}')
print(f'Murex   (CSV read_csv)      : {df_murex_csv.shape}')
print(f'Bloomberg (CSV simule)      : {df_bloomberg.shape}')
print(f'Refinitiv (JSON simule)     : {df_refinitiv.shape}')
print()

# --- Controle inter-format Murex : SQL doit == CSV (tolerance float)
def _norm_murex(dfm):
    dfm = dfm.drop(columns='source').sort_values('trade_id').reset_index(drop=True)
    for c in ['notional_eur', 'price', 'quantity', 'default_flag']:
        dfm[c] = pd.to_numeric(dfm[c], errors='coerce')
    return dfm


m_sql = _norm_murex(df_murex_sql)
m_csv = _norm_murex(df_murex_csv)
same_rows = len(m_sql) == len(m_csv)
same_keys = (m_sql['trade_id'] == m_csv['trade_id']).all()
num_diff = sum(
    not np.allclose(m_sql[c], m_csv[c], equal_nan=True, atol=1e-6)
    for c in ['notional_eur', 'price', 'quantity', 'default_flag']
)
print(f'Coherence Murex SQL vs CSV : rows={same_rows}, keys={same_keys}, '
      f'num_cols_divergentes={num_diff}')

# --- Consolidation trois flux : Murex <- Bloomberg (on trade_id)
#     puis <- Refinitiv (on counterparty_id)
# Nota : les duplicats trade_id (anomalie A1) gonflent naturellement
# la jointure avec Bloomberg (cartesien local), ce qui est attendu.
df_consolide = (
    df_murex_sql.drop(columns='source')
    .merge(df_bloomberg.drop(columns='source'), on='trade_id', how='left')
    .merge(df_refinitiv.drop(columns='source'),
           on='counterparty_id', how='left')
)
print(f'Dataset consolide apres jointures : {df_consolide.shape} '
      f'(vs raw {df_raw_consolide.shape})')

# --- Verification fonctionnelle : couverture et perimetre
raw_keys = set(df_raw_consolide['trade_id'])
recon_keys = set(df_consolide['trade_id'])
print(f'Couverture trade_id : raw={len(raw_keys)}, '
      f'reconstruit={len(recon_keys)}, '
      f'manquants={len(raw_keys - recon_keys)}')
print(f'Colonnes reconstruites : '
      f'{sorted(set(df_consolide.columns) & set(df_raw_consolide.columns))}')
print()


# ============================================================
# CELLULE 2 - Profiling initial (Etape 2 du cours)
# ============================================================

def load_typed():
    df = pd.read_csv(RAW_CSV, na_values=GLOBAL_SENTINELS)
    for col, vals in COLUMN_SENTINELS.items():
        df[col] = df[col].replace(vals, np.nan)
    df['trade_date'] = pd.to_datetime(df['trade_date'], errors='coerce')
    df['settlement_date'] = pd.to_datetime(df['settlement_date'],
                                           errors='coerce')
    for c in ['notional_eur', 'price', 'bid', 'ask', 'mid_price',
              'volatility_30d', 'country_risk']:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    return df


df = load_typed()
df_audit = df.copy()
df_audit['counterparty_name_hash'] = df_audit['counterparty_name'].apply(pseudo)
df_audit['trader_id_hash'] = df_audit['trader_id'].apply(pseudo)
df_audit = df_audit.drop(columns=['counterparty_name', 'trader_id'])

print('=' * 70)
print('CELLULE 2 - Profiling initial')
print('=' * 70)
print(f'Shape              : {df_audit.shape}')
print(f'Periode couverte   : {df_audit["trade_date"].min().date()} -> '
  f'{df_audit["trade_date"].max().date()}')
print(f'Contreparties      : {df_audit["counterparty_id"].nunique()}')
print(f'Traders (hash)     : {df_audit["trader_id_hash"].nunique()}')
print(f'ISIN distincts     : {df_audit["isin"].nunique()}')
print()

print('--- Dtypes ---')
print(df_audit.dtypes)
print()

print('--- Taux de valeurs manquantes (apres coercion sentinels) ---')
na = pd.concat([df_audit.isna().sum(), (df_audit.isna().mean() * 100).round(2)],
               axis=1, keys=['n_na', 'pct_na'])
print(na[na['n_na'] > 0].sort_values('n_na', ascending=False))
print()

print('--- Describe numerique ---')
num_cols = df_audit.select_dtypes(include=[np.number]).columns.tolist()
print(df_audit[num_cols].describe().round(3))
print()

print('--- Cardinalite des colonnes categorielles ---')
cat_cols = ['asset_class', 'credit_rating', 'sector',
    'counterparty_id', 'trader_id_hash', 'counterparty_name_hash']
for c in cat_cols:
    print(f'  {c:<20s} : {df_audit[c].nunique()} modalites')
print()

print('--- Distribution asset_class (brut) ---')
print(df_audit['asset_class'].value_counts(dropna=False))
print()

print('--- Distribution credit_rating (brut) ---')
print(df_audit['credit_rating'].value_counts(dropna=False))
print()

print('--- Doublons ---')
print(f'  Doublons exacts : {df_audit.duplicated().sum()}')
print(f'  Doublons sur trade_id : {df_audit.duplicated("trade_id").sum()}')
print()

print('--- Correlations bid / ask / mid_price / price ---')
print(df_audit[['bid', 'ask', 'mid_price', 'price']].corr().round(4))
print()


# ============================================================
# CELLULE 3 - Detection des 11 anomalies + ISO 25012
# ============================================================
# Chaque anomalie est mappee sur une des 6 dimensions qualite
# ISO/IEC 25012 (cours DCLE821 Partie 2) :
#   Completude / Exactitude / Coherence / Unicite / Validite / Actualite

anomalies = []


def add(cat, iso, col, n, severity, rule, strategy):
    anomalies.append({
        'categorie': cat,
        'iso_25012': iso,
        'colonne': col,
        'n_lignes': int(n),
        'pct': round(100 * n / len(df), 2),
        'criticite': severity,
        'regle_metier_violee': rule,
        'strategie_traitement': strategy,
    })


# --- Niveau 1 : classiques ---

n = df.duplicated('trade_id').sum()
add('N1 Doublons', 'Unicite', 'trade_id', n, 'HAUTE',
    'trade_id doit etre unique (cle primaire Murex)',
    'drop_duplicates(subset="trade_id") en conservant la ligne la plus '
    'recente (max trade_date/settlement_date)')

# Sentinelles comptees sur le CSV brut lu en str
df_raw_str = pd.read_csv(RAW_CSV, dtype=str, keep_default_na=False)
all_sentinels = GLOBAL_SENTINELS + ['99999', '0.0']
sent_mask = df_raw_str.isin(all_sentinels)
n_sent = sent_mask.any(axis=1).sum()
cols_sent = sent_mask.sum()
cols_sent = cols_sent[cols_sent > 0]
add('N1 Sentinelles', 'Completude',
    ','.join(cols_sent.index.tolist()), n_sent, 'HAUTE',
    'Sentinelles "N/A","#N/A","-","0.0","99999" utilisees comme marqueurs NaN',
    'pd.read_csv(na_values=[...]) des l\'import ; sentinelles colonne-'
    'specifiques traitees apres')

n = (~df['asset_class'].isin(VALID_ASSET_CLASS)).sum()
add('N1 Casse/Format', 'Validite', 'asset_class', n, 'MOYENNE',
    'asset_class doit appartenir a {equity, bond, derivative, fx}',
    'Mapping referentiel (EQ/Equity/EQUITY -> equity, DERIV/OPT -> derivative, '
    'FOREX/FX -> fx, FI/Fixed Income -> bond)')

n_cr = df['credit_rating'].isna().sum()
n_vol = df['volatility_30d'].isna().sum()
add('N1 NaN', 'Completude', 'credit_rating', n_cr, 'HAUTE',
    'Taux NaN ~15% - colonne critique pour le modele de risque',
    'Imputation par mode groupe counterparty_id + flag credit_rating_imputed; '
    'sinon categorie "UNRATED"')
add('N1 NaN', 'Completude', 'volatility_30d', n_vol, 'MOYENNE',
    'Taux NaN ~14% apres coercion sentinels',
    'Imputation mediane groupee (asset_class, sector) + flag')

# --- Niveau 2 : metier financier ---

n = (df['settlement_date'] < df['trade_date']).sum()
add('N2 Coherence dates', 'Coherence', 'settlement_date', n, 'HAUTE',
    'T+2 : settlement_date >= trade_date (impossible de regler avant le trade)',
    'Recalcul settlement_date = trade_date + 2 jours ouvres')

n = (df['bid'] > df['ask']).sum()
add('N2 Incoherence marche', 'Coherence', 'bid/ask', n, 'HAUTE',
    'bid < ask sinon opportunite d\'arbitrage (impossible)',
    'Inversion (bid, ask) = (ask, bid) apres verification du spread')

mid_theo = (df['bid'] + df['ask']) / 2
tol = mid_theo.abs() * 0.001
n = ((df['mid_price'] - mid_theo).abs() > tol).sum()
add('N2 Calcul errone', 'Exactitude', 'mid_price', n, 'MOYENNE',
    'mid_price = (bid + ask) / 2 par definition',
    'Recalcul mid_price = (bid + ask) / 2 apres correction bid/ask')

lo = df['bid'] * 0.995
hi = df['ask'] * 1.005
n = ((df['price'] < lo) | (df['price'] > hi)).sum()
add('N2 Prix hors fourchette', 'Validite', 'price', n, 'HAUTE',
    'Prix d\'execution hors fourchette bid/ask +/-0.5% : '
    'operationnellement impossible',
    'Winsorisation sur [lo, hi] ; suppression si ecart > 5% avec log')

n = (df['notional_eur'] <= 0).sum()
add('N2 Notional negatif', 'Validite', 'notional_eur', n, 'HAUTE',
    'notional_eur > 0 sauf position short explicitement flaggee',
    'Suppression si aucun flag short ; sinon abs() + colonne is_short')

# --- Niveau 3 : avances / multivaries ---

mask10 = df['credit_rating'].isin(['AAA', 'AA', 'A']) & (df['default_flag'] == 1)
n = mask10.sum()
add('N3 Contradiction', 'Coherence', 'credit_rating/default_flag',
    n, 'CRITIQUE',
    'Une contrepartie AAA/AA/A ne peut pas etre en defaut - contamine la cible',
    'Rebasculer credit_rating vers "D" (source = defaut observe) OU exclure '
    'de l\'entrainement avec flag audit')

from sklearn.ensemble import IsolationForest  # noqa: E402
mv = df[['price', 'volume_j', 'volatility_30d']].dropna()
iso = IsolationForest(contamination=0.02, random_state=42)
pred = iso.fit_predict(mv)
n = int((pred == -1).sum())
add('N3 Outliers multivaries', 'Exactitude',
    'price,volume_j,volatility_30d', n, 'MOYENNE',
    'Prix extreme sur instrument a faible volume - pattern suspect '
    'non detectable en univarie',
    'Isolation Forest (contamination=2%) + revue manuelle ; flag outlier_mv')

# --- Anomalies additionnelles audit qualite (cours DCLE821) ---
# Le cours liste 8 types d'anomalies ; les 3 dernieres (erreur de
# type, donnees non pertinentes, desequilibre de classes) plus la
# dimension Actualite ISO 25012 ne sont pas couvertes par les 11
# anomalies du brief mais doivent figurer dans un audit serieux.

# A13 - Erreur de type colonne (cours type 6)
df_no_coerce = pd.read_csv(RAW_CSV)  # coercion pandas par defaut
expected_numeric = ['notional_eur', 'price', 'bid', 'ask', 'mid_price',
                    'volume_j', 'volatility_30d', 'country_risk',
                    'quantity', 'default_flag']
type_errors = [c for c in expected_numeric
               if not pd.api.types.is_numeric_dtype(df_no_coerce[c])]
add('Audit Erreur de type', 'Validite', ','.join(type_errors),
    len(type_errors), 'HAUTE',
    'Colonnes attendues numeriques mais arrivees en object (sentinelles '
    'string melangees avec les nombres)',
    'Coercion explicite pd.to_numeric(..., errors="coerce") apres '
    'remplacement des sentinelles colonne-specifiques')

# A14 - Desequilibre de classes sur la cible (cours type 8)
n_pos = int((df['default_flag'] == 1).sum())
n_neg = int((df['default_flag'] == 0).sum())
imb_ratio = round(n_neg / max(n_pos, 1), 2)
add('Audit Desequilibre cible', 'Exactitude', 'default_flag', n_pos,
    'HAUTE',
    f'Distribution {n_neg}/{n_pos} (ratio {imb_ratio}:1) - cible du '
    f'modele de scoring fortement desequilibree',
    'Stratification au split, class_weight="balanced" sur le modele, '
    'ou SMOTE controle ; metrique d\'evaluation = AUC-ROC plutot '
    'qu\'accuracy')

# A15 - Actualite des donnees (dimension ISO manquante + Art.5 RGPD)
today = pd.Timestamp.today().normalize()
max_trade = df['trade_date'].max()
months_late = int((today - max_trade).days / 30)
add('Audit Actualite', 'Actualite', 'trade_date', len(df),
    'CRITIQUE' if months_late > 12 else 'MOYENNE',
    f'Donnees datees du {max_trade.date()} - audit du '
    f'{today.date()} = {months_late} mois de retard. Art. 5 RGPD '
    f'(donnees a jour) + BCBS 239 P3 (completude temporelle)',
    'Demander un export rafraichi avant entrainement du modele de '
    'scoring ; sinon documenter la limite et restreindre la portee '
    'du modele a une fenetre historique')

anomalies_df = pd.DataFrame(anomalies)

# 11 anomalies attendues par le brief (A1-A11) :
# - A4/A5 (NaN credit_rating + volatility_30d) sont fusionnees
#   en une seule entree metier.
a_cr = anomalies_df.iloc[3]
a_vol = anomalies_df.iloc[4]
missing_row = {
  'categorie': 'N1 Valeurs manquantes',
  'iso_25012': 'Completude',
  'colonne': 'credit_rating,volatility_30d',
  'n_lignes': int(a_cr['n_lignes'] + a_vol['n_lignes']),
  'pct': round(100 * (int(a_cr['n_lignes']) + int(a_vol['n_lignes'])) / len(df), 2),
  'criticite': 'HAUTE',
  'regle_metier_violee': 'Valeurs manquantes sur credit_rating et volatility_30d',
  'strategie_traitement': (
    'credit_rating: mode groupe counterparty_id + flag; '
    'volatility_30d: mediane groupee (asset_class, sector) + flag'
  ),
}

required_anomalies_df = pd.DataFrame([
  anomalies_df.iloc[0].to_dict(),
  anomalies_df.iloc[1].to_dict(),
  anomalies_df.iloc[2].to_dict(),
  missing_row,
  anomalies_df.iloc[5].to_dict(),
  anomalies_df.iloc[6].to_dict(),
  anomalies_df.iloc[7].to_dict(),
  anomalies_df.iloc[8].to_dict(),
  anomalies_df.iloc[9].to_dict(),
  anomalies_df.iloc[10].to_dict(),
  anomalies_df.iloc[11].to_dict(),
])

constats_df = pd.DataFrame([
  {
    'constat_id': 'C1',
    'constat': 'Erreur de type',
    'dimension_qualite': anomalies_df.iloc[12]['iso_25012'],
    'colonne': anomalies_df.iloc[12]['colonne'],
    'n_lignes': int(anomalies_df.iloc[12]['n_lignes']),
    'detail': anomalies_df.iloc[12]['regle_metier_violee'],
    'strategie_traitement': anomalies_df.iloc[12]['strategie_traitement'],
  },
  {
    'constat_id': 'C2',
    'constat': 'Desequilibre de classes',
    'dimension_qualite': anomalies_df.iloc[13]['iso_25012'],
    'colonne': anomalies_df.iloc[13]['colonne'],
    'n_lignes': int(anomalies_df.iloc[13]['n_lignes']),
    'detail': anomalies_df.iloc[13]['regle_metier_violee'],
    'strategie_traitement': anomalies_df.iloc[13]['strategie_traitement'],
  },
  {
    'constat_id': 'C3',
    'constat': 'Actualite / fraicheur des donnees',
    'dimension_qualite': anomalies_df.iloc[14]['iso_25012'],
    'colonne': anomalies_df.iloc[14]['colonne'],
    'n_lignes': int(anomalies_df.iloc[14]['n_lignes']),
    'detail': anomalies_df.iloc[14]['regle_metier_violee'],
    'strategie_traitement': anomalies_df.iloc[14]['strategie_traitement'],
  },
  {
    'constat_id': 'C4',
    'constat': 'Ecart de volumetrie brief vs fichier livre',
    'dimension_qualite': 'Conformite documentaire',
    'colonne': 'n/a',
    'n_lignes': len(df),
    'detail': 'Brief=8 742 lignes, fichier fourni=8 950 lignes',
    'strategie_traitement': 'Documenter explicitement la volumetrie retenue dans le perimetre et la note methodologique',
  },
])

print('=' * 70)
print('CELLULE 3 - Detection des anomalies et constats complementaires')
print('=' * 70)
print(required_anomalies_df[['categorie', 'iso_25012', 'colonne',
             'n_lignes', 'pct', 'criticite']].to_string(index=False))
print()
print('--- Synthese par dimension ISO 25012 (anomalies requises) ---')
print(required_anomalies_df.groupby('iso_25012')['n_lignes']
      .agg(['count', 'sum'])
      .rename(columns={'count': 'n_anomalies', 'sum': 'n_lignes_impactees'}))
print()
print(f'TOTAL anomalies requises : {len(required_anomalies_df)}')
print(f'TOTAL constats complementaires : {len(constats_df)}')

required_anomalies_df.to_csv(ANOMALIES_CSV, index=False, encoding='utf-8')
constats_df.to_csv(CONSTATS_CSV, index=False, encoding='utf-8')
print(f'-> Export : {ANOMALIES_CSV} (A1-A11)')
print(f'-> Export : {CONSTATS_CSV} (C1-C4)')
print()


# ============================================================
# CELLULE 4 - Visualisations
# ============================================================

fig, axes = plt.subplots(2, 2, figsize=(14, 10))
fig.suptitle('TradeCleanse - Audit initial (QuantAxis Capital)',
             fontsize=14, fontweight='bold')

ax = axes[0, 0]
na_pct = (df_audit.isna().mean() * 100).sort_values()
na_pct = na_pct[na_pct > 0]
ax.barh(na_pct.index, na_pct.values, color='#c0504d')
ax.set_xlabel('% valeurs manquantes')
ax.set_title('Taux de NaN par colonne')

ax = axes[0, 1]
vc = df_audit['asset_class'].value_counts().head(20)
ax.barh(vc.index[::-1], vc.values[::-1], color='#4f81bd')
ax.set_title('asset_class - variantes brutes detectees')
ax.set_xlabel('Occurrences')

ax = axes[1, 0]
inv = df_audit['bid'] > df_audit['ask']
ax.scatter(df_audit.loc[~inv, 'bid'], df_audit.loc[~inv, 'ask'],
           s=4, alpha=0.3, color='#4f81bd', label='OK')
ax.scatter(df_audit.loc[inv, 'bid'], df_audit.loc[inv, 'ask'],
           s=10, alpha=0.8, color='#c0504d',
           label=f'bid>ask ({inv.sum()})')
lims = [df_audit['bid'].min(), df_audit['bid'].max()]
ax.plot(lims, lims, 'k--', lw=0.8)
ax.set_xscale('log'); ax.set_yscale('log')
ax.set_xlabel('bid'); ax.set_ylabel('ask')
ax.set_title('Scatter bid vs ask (log-log)')
ax.legend()

ax = axes[1, 1]
delta = (df_audit['settlement_date'] - df_audit['trade_date']).dt.days
ax.hist(delta.dropna(), bins=range(-5, 15), color='#9bbb59',
        edgecolor='black')
ax.axvline(0, color='red', linestyle='--', lw=1)
ax.set_xlabel('settlement_date - trade_date (jours)')
ax.set_ylabel('Frequence')
ax.set_title(f'Delai de reglement '
             f'(negatifs = {int((delta < 0).sum())} anomalies)')

plt.tight_layout(rect=[0, 0, 1, 0.96])
plt.savefig(REPORT_PNG, dpi=120)
print(f'-> Visualisations sauvegardees : {REPORT_PNG}')
print()


# ============================================================
# CELLULE 5 - Rapport HTML profiling automatique
# ============================================================
# Le cours nomme ydata_profiling comme outil cle. Il n'est pas
# compatible avec Python 3.14 (cap a 3.13), on substitue sweetviz
# qui couvre la meme fonction (rapport HTML auto-genere).

HTML_REPORT = os.path.join(DOCS_DIR, '01_profiling_sweetviz.html')
try:
    import sweetviz as sv
    report = sv.analyze(df_audit, target_feat='default_flag')
    report.show_html(filepath=HTML_REPORT, open_browser=False, layout='vertical')
    print('=' * 70)
    print('CELLULE 5 - Rapport HTML profiling (sweetviz)')
    print('=' * 70)
    print(f'-> {HTML_REPORT}')
    print()
except Exception as e:
    print(f'[sweetviz] indisponible : {e}')


# ============================================================
# CELLULE 6 - Rapport d'audit Markdown (livrable 1)
# ============================================================
# Le spec exige "un document structure". On consolide tout ce qui
# precede dans un fichier lisible par le Risk Officer.

AUDIT_MD = os.path.join(DOCS_DIR, '01_audit_report.md')


def build_audit_report(path):
    iso_synth = (required_anomalies_df.groupby('iso_25012')['n_lignes']
                 .agg(['count', 'sum'])
                 .rename(columns={'count': 'n_anomalies',
                                  'sum': 'n_lignes_impactees'}))

    na_full = pd.concat([df_audit.isna().sum(),
               (df_audit.isna().mean() * 100).round(2)],
                        axis=1, keys=['n_na', 'pct_na'])
    na_full = na_full.sort_values('n_na', ascending=False)

    asset_top = df_audit['asset_class'].value_counts().head(20)
    rating_full = df_audit['credit_rating'].value_counts(dropna=False)
    corr = df_audit[['bid', 'ask', 'mid_price', 'price']].corr().round(4)
    desc = df_audit.select_dtypes(include=[np.number]).describe().round(3)

    required_map = {i + 1: required_anomalies_df.iloc[i]
                    for i in range(len(required_anomalies_df))}

    lines = []
    P = lines.append

    # --- Header
    P('# Rapport d\'Audit Qualite des Donnees -- TradeCleanse')
    P('## QuantAxis Capital -- Livrable 1 (DCLE821)')
    P('')
    P(f'**Date de l\'audit :** {pd.Timestamp.today().date()}  ')
    P('**Auditeur :** Data Engineer / Chef de Projet IA  ')
    P('**Perimetre principal :** audit du dataset consolide '
      '`tradecleanse_raw.csv`. Verifications complementaires : '
      'coherence de collecte a partir de sources brutes Murex '
      'et simulations Bloomberg/Refinitiv.  ')
    P('**Reference reglementaire :** BCBS 239 (P2, P3, P6) ; '
      'RGPD Art. 5 ; ISO/IEC 25012  ')
    P('')
    P('---')
    P('')

    # --- 1. Synthese executive
    P('## 1. Synthese executive')
    P('')
    total_anom = len(required_anomalies_df)
    total_impact = int(required_anomalies_df['n_lignes'].sum())
    P(f'L\'audit du dataset `tradecleanse_raw.csv` ({df_audit.shape[0]} '
      f'lignes x {df_audit.shape[1]} colonnes, periode '
      f'{df_audit["trade_date"].min().date()} -> {df_audit["trade_date"].max().date()}) '
      f'identifie les **11 anomalies injectees attendues par le brief**, '
      f'ainsi que **4 constats complementaires de qualite**. Le dataset '
      f'n\'est **pas utilisable en l\'etat** pour entrainer un modele '
      f'de scoring de risque de contrepartie.')
    P('')
    P('**Note methodologique :** le brief annonce 8 742 observations, '
      'tandis que le fichier `tradecleanse_raw.csv` effectivement fourni '
      'contient 8 950 lignes. L\'audit a donc ete realise sur le fichier '
      'livre, tel quel.')
    P('')
    P('Les trois points les plus critiques :')
    P('')
    P('1. **Contradiction credit_rating / default_flag** (97 lignes) -- '
      'des contreparties notees AAA/AA/A sont marquees en defaut. '
      'C\'est exactement le pattern qui explique pourquoi le premier '
      'modele a sous-estime le risque sur des emetteurs ayant fait '
      'defaut six mois plus tard : la cible elle-meme est contaminee.')
    P('2. **Sentinelles non normalisees** sur `volatility_30d`, '
      '`credit_rating`, `country_risk` (~28% des lignes) -- ces '
      'valeurs ("N/A", "#N/A", "-", "0.0", "99999") passent '
      'silencieusement sous le radar d\'`isnull()` et faussent les '
      'statistiques d\'entrainement.')
    P('3. **Donnees obsoletes** -- l\'export date du '
      f'{max_trade.date()}, soit ~{months_late} mois de retard sur '
      f'l\'audit ({today.date()}). Cette observation est traitee '
      f'comme un constat complementaire de gouvernance, et non comme '
      f'une des 11 anomalies injectees.')
    P('')

    # --- 2. Collecte multi-sources
    P('## 2. Perimetre et collecte multi-sources')
    P('')
    P('**Perimetre principal de l\'audit :** le dataset consolide '
      '`tradecleanse_raw.csv`.  ')
    P('**Sources complementaires analysees a titre de tracabilite :** '
      'exports Murex CSV/SQL et simulations Bloomberg/Refinitiv, '
      'afin de verifier la coherence de la collecte multi-sources.')
    P('')
    P('| Source | Format | Lignes | Colonnes contribuees |')
    P('|---|---|---|---|')
    P(f'| Murex (SQL) | `executescript` SQLite | {len(df_murex_sql)} | '
      f'{len(df_murex_sql.columns) - 1} |')
    P(f'| Murex (CSV) | `read_csv` parametre | {len(df_murex_csv)} | '
      f'{len(df_murex_csv.columns) - 1} |')
    P(f'| Bloomberg (CSV) | `StringIO` simule | {len(df_bloomberg)} | '
      f'{len(df_bloomberg.columns) - 1} |')
    P(f'| Refinitiv (JSON) | `json_normalize` | {len(df_refinitiv)} | '
      f'{len(df_refinitiv.columns) - 1} |')
    P('')
    P(f'**Controle de coherence inter-format Murex** : SQL vs CSV -- '
      f'rows={same_rows}, keys={same_keys}, '
      f'colonnes numeriques divergentes={num_diff}.  ')
    P(f'**Consolidation de controle** : Murex <- Bloomberg (jointure `trade_id`) '
      f'<- Refinitiv (jointure `counterparty_id`). Resultat '
      f'{df_consolide.shape[0]} lignes (les {df.duplicated("trade_id").sum()} '
      f'doublons trade_id de l\'anomalie A1 produisent une '
      f'multiplication locale lors du merge avec Bloomberg, ce qui '
      f'est attendu).')
    P('')

    # --- 3. Data dictionnaire
    P('## 3. Data Dictionnaire')
    P('')
    P('Le dictionnaire complet des 20 colonnes (Nom / Type / '
      'Valeurs valides / Nullable / Contraintes / Source / '
      'Responsable) est documente dans '
      '[`docs/data_dictionary.md`](data_dictionary.md).')
    P('')
    P(f'Total : **{len(data_dict_df)} colonnes** documentees, dont '
      f'**2 colonnes pseudonymisees avant analyse** (`counterparty_name`, `trader_id`) '
      f'et **1 cle primaire** (`trade_id`).')
    P('')

    # --- 4. Profiling initial
    P('## 4. Profiling initial')
    P('')
    P('### 4.1 Forme generale')
    P('')
    P(f'- **Shape** : {df_audit.shape[0]} lignes x {df_audit.shape[1]} colonnes')
    P(f'- **Periode couverte** : '
      f'{df_audit["trade_date"].min().date()} -> {df_audit["trade_date"].max().date()} '
      f'(~{(df_audit["trade_date"].max() - df_audit["trade_date"].min()).days} jours)')
    P(f'- **Contreparties uniques** : {df_audit["counterparty_id"].nunique()}')
    P(f'- **Traders uniques (hash)** : {df_audit["trader_id_hash"].nunique()}')
    P(f'- **ISIN distincts** : {df_audit["isin"].nunique()}')
    P(f'- **Doublons exacts trade_id** : {df_audit.duplicated("trade_id").sum()}')
    P('')

    P('### 4.2 Taux de completude par colonne (ISO 25012 -- Completude)')
    P('')
    P('| Colonne | NaN | % NaN |')
    P('|---|---|---|')
    for c, row in na_full.iterrows():
        if row['n_na'] > 0:
            P(f'| `{c}` | {int(row["n_na"])} | {row["pct_na"]:.2f} |')
    P('')
    completude = round(100 - df_audit.isna().mean().mean() * 100, 2)
    P(f'**Completude globale (apres coercion sentinels)** : {completude} %')
    P('')

    P('### 4.3 Statistiques descriptives (colonnes numeriques)')
    P('')
    P('```')
    P(desc.to_string())
    P('```')
    P('')

    P('### 4.4 Cardinalite des colonnes categorielles')
    P('')
    P('| Colonne | Modalites distinctes |')
    P('|---|---|')
    for c in ['asset_class', 'credit_rating', 'sector',
          'counterparty_id', 'trader_id_hash', 'counterparty_name_hash']:
        P(f'| `{c}` | {df_audit[c].nunique()} |')
    P('')
    P('Note : `asset_class` devrait avoir 4 modalites (referentiel '
      'normalise) -- on en detecte **20**, signal d\'une absence de '
      'normalisation a la source (anomalie A3).')
    P('')

    P('### 4.5 Distribution `asset_class` (toutes variantes brutes)')
    P('')
    P('| Variante | Occurrences |')
    P('|---|---|')
    for v, n in asset_top.items():
        P(f'| `{v}` | {n} |')
    P('')

    P('### 4.6 Distribution `credit_rating`')
    P('')
    P('| Rating | Occurrences |')
    P('|---|---|')
    for v, n in rating_full.items():
        label = 'NaN' if pd.isna(v) else v
        P(f'| `{label}` | {n} |')
    P('')

    P('### 4.7 Correlations bid / ask / mid_price / price')
    P('')
    P('```')
    P(corr.to_string())
    P('```')
    P('')
    P('Toutes les correlations sont superieures a 0.98. Les '
      'incoherences detectees (bid > ask, mid != (bid+ask)/2, '
      'price hors fourchette) ne ressortent **pas** en correlation '
      'lineaire -- elles sont noyees dans le bruit. Cette observation '
      'justifie une detection par regle metier explicite plutot '
      'qu\'une detection statistique.')
    P('')

    P('### 4.8 Equilibre de la cible `default_flag`')
    P('')
    P(f'- Defaut (1) : **{n_pos}** lignes')
    P(f'- Sain  (0) : **{n_neg}** lignes')
    P(f'- Ratio : **{imb_ratio}:1** (constat complementaire C2)')
    P('')

    # --- 5. Anomalies
    P('## 5. Anomalies detectees')
    P('')
    P('Le brief attend l\'identification des 11 anomalies injectees. '
      'L\'audit identifie ces 11 anomalies, ainsi que 4 constats '
      'complementaires de qualite.')
    P('')

    P('### 5.1 Anomalies requises par le brief (11)')
    P('')
    P('| # | Anomalie requise | Lignes impactees |')
    P('|---|---|---|')
    P(f'| 1 | Doublons sur `trade_id` | {int(required_map[1]["n_lignes"])} |')
    P(f'| 2 | Valeurs sentinelles | {int(required_map[2]["n_lignes"])} |')
    P(f'| 3 | Casse incoherente sur `asset_class` | {int(required_map[3]["n_lignes"])} |')
    P(f'| 4 | Valeurs manquantes sur `credit_rating` et `volatility_30d` | {int(required_map[4]["n_lignes"])} |')
    P(f'| 5 | `settlement_date < trade_date` | {int(required_map[5]["n_lignes"])} |')
    P(f'| 6 | `bid > ask` | {int(required_map[6]["n_lignes"])} |')
    P(f'| 7 | `mid_price` incoherent | {int(required_map[7]["n_lignes"])} |')
    P(f'| 8 | `price` hors fourchette | {int(required_map[8]["n_lignes"])} |')
    P(f'| 9 | `notional_eur` negatif | {int(required_map[9]["n_lignes"])} |')
    P(f'| 10 | Contradiction `credit_rating` / `default_flag` | {int(required_map[10]["n_lignes"])} |')
    P(f'| 11 | Outliers multivaries sur `price`, `volume_j`, `volatility_30d` | {int(required_map[11]["n_lignes"])} |')
    P('')

    P('### 5.2 Constats complementaires issus de l\'audit')
    P('')
    P('| ID | Constat complementaire | Detail |')
    P('|---|---|---|')
    for _, r in constats_df.iterrows():
        P(f'| {r["constat_id"]} | {r["constat"]} | {r["detail"]} |')
    P('')

    P('### 5.3 Observations complementaires de gouvernance')
    P('')
    P(f'- Anciennete du jeu de donnees : derniere date de trade {max_trade.date()} (audit {today.date()}).')
    P('- Risque potentiel de derive temporelle des patterns de marche et de defaut.')
    P('- Recommandation : refresh des donnees avant usage en production.')
    P('')

    P('### 5.4 Synthese par dimension qualite ISO/IEC 25012')
    P('')
    P('| Dimension | Nb anomalies | Lignes impactees |')
    P('|---|---|---|')
    for dim, row in iso_synth.iterrows():
        P(f'| {dim} | {int(row["n_anomalies"])} | '
          f'{int(row["n_lignes_impactees"])} |')
    P('')
    P('Les dimensions ISO 25012 sont couvertes sur les anomalies requises ; '
      'la dimension `Actualite` est suivie dans le constat complementaire C3.')
    P('')

    # --- 6. Strategie de traitement
    P('## 6. Strategie de traitement des anomalies requises')
    P('')
    P('Chaque decision est justifiee par une **regle metier**, pas '
      'seulement par un critere statistique (contrainte non '
      'negociable du brief).')
    P('')
    P('| # | Colonne | Strategie | Justification metier |')
    P('|---|---|---|---|')
    for i, r in required_anomalies_df.iterrows():
        P(f'| A{i+1} | `{r["colonne"]}` | {r["strategie_traitement"]} | '
          f'{r["regle_metier_violee"]} |')
    P('')

    P('## 7. Strategie de traitement des constats complementaires')
    P('')
    P('| ID | Constat | Strategie |')
    P('|---|---|---|')
    for _, r in constats_df.iterrows():
      P(f'| {r["constat_id"]} | {r["constat"]} | {r["strategie_traitement"]} |')
    P('')

    # --- 7. Conclusion
    P('## 8. Conclusion et next steps')
    P('')
    P('Le dataset est **gravement contamine** -- aussi bien sur les '
      'features (sentinelles, prix hors fourchette, contradictions '
      'bid/ask) que sur la cible elle-meme (`default_flag` vs '
      '`credit_rating`). Tout entrainement de modele en l\'etat '
      'reproduira l\'incident initial (sous-estimation des defauts '
      'sur AAA/AA).')
    P('')
    P('**Next steps** :')
    P('')
    P('1. Executer le pipeline `02_cleaning_pipeline.py` -- ')
    P('   ce livrable consomme directement '
      '`01_anomalies_report.csv` comme catalogue de transformations.')
    P('2. Valider le dataset nettoye via `03_validation.py` '
      '(suite Great Expectations -- 12+ expectations).')
    P('3. Soumettre la note BCBS 239 au Risk Officer (livrable 4).')
    P('4. **Demande prioritaire au Data Engineering** : export '
      'rafraichi 2025-2026 avant tout entrainement productif '
      '(constat complementaire C3).')
    P('')
    P('---')
    P('')
    P('**Annexes** :')
    P('')
    P('- [`data_dictionary.md`](data_dictionary.md) -- dictionnaire complet')
    P('- [`01_anomalies_report.csv`](../01_anomalies_report.csv) -- '
      'anomalies requises (A1-A11)')
    P('- [`01_constats_complementaires.csv`](../01_constats_complementaires.csv) -- '
      'constats complementaires (C1-C4)')
    P('- [`01_profiling_sweetviz.html`](01_profiling_sweetviz.html) -- '
      'rapport HTML auto-genere')
    P('- [`01_profiling_report.png`](../01_profiling_report.png) -- '
      'visualisations cles')
    P('')

    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))


build_audit_report(AUDIT_MD)

print('=' * 70)
print('CELLULE 6 - Rapport d\'audit Markdown')
print('=' * 70)
print(f'-> {AUDIT_MD}')
print()

print('=' * 70)
print('AUDIT TERMINE')
print('=' * 70)
