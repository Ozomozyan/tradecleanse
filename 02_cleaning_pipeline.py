# ============================================================
# TRADECLEANSE - LIVRABLE 2 : Pipeline Python Complet
# DCLE821 - QuantAxis Capital
# ============================================================
# Pipeline automatise, reproductible, loggue et trace :
#   1. Extraction simulee des 3 sources (Bloomberg CSV / Murex SQL / Refinitiv JSON)
#   2. Consolidation avec colonne source_system et copie brute immuable
#   3. Classe DataCleaner avec 10 etapes chainees et justifiees metier
#   4. Rapport de qualite avant/apres + Data Quality Score
#   5. Ecriture du dataset nettoye et des logs
# ============================================================

import os
import json
import hashlib
import logging
import sqlite3
import warnings
from dataclasses import dataclass, field
from typing import Dict, List

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import IsolationForest

warnings.filterwarnings("ignore")

# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SOURCES_DIR = os.path.join(DATA_DIR, "sources")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
os.makedirs(SOURCES_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)

RAW_CSV = os.path.join(DATA_DIR, "tradecleanse_raw.csv")
BLOOMBERG_CSV = os.path.join(SOURCES_DIR, "bloomberg_market.csv")
MUREX_SQLITE = os.path.join(SOURCES_DIR, "murex_trades.sqlite")
REFINITIV_JSON = os.path.join(SOURCES_DIR, "refinitiv_counterparties.json")
CLEAN_CSV = os.path.join(DATA_DIR, "tradecleanse_clean.csv")
QUALITY_REPORT = os.path.join(REPORTS_DIR, "quality_report.json")
LOG_FILE = os.path.join(BASE_DIR, "tradecleanse_pipeline.log")

SENTINEL_STRINGS = ["", " ", "#N/A", "N/A", "NA", "NaN", "nan", "null", "NULL",
                   "None", "none", "-", "--", "#VALUE!", "#REF!", "nd", "ND", "?"]

# Lineage colonnes -> systeme source (referentiel metier QuantAxis)
COLUMN_LINEAGE = {
    # Bloomberg (marche)
    "isin": "Bloomberg", "price": "Bloomberg", "bid": "Bloomberg", "ask": "Bloomberg",
    "mid_price": "Bloomberg", "volume_j": "Bloomberg", "volatility_30d": "Bloomberg",
    # Murex (front office)
    "trade_id": "Murex", "counterparty_id": "Murex", "trade_date": "Murex",
    "settlement_date": "Murex", "asset_class": "Murex", "notional_eur": "Murex",
    "quantity": "Murex", "trader_id": "Murex",
    # Refinitiv (credit & reference)
    "counterparty_name": "Refinitiv", "credit_rating": "Refinitiv",
    "default_flag": "Refinitiv", "sector": "Refinitiv", "country_risk": "Refinitiv",
}

# ------------------------------------------------------------
# Logging : fichier + console, un seul handler
# ------------------------------------------------------------
logger = logging.getLogger("tradecleanse")
logger.setLevel(logging.INFO)
logger.handlers.clear()
_fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
_fh = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
_fh.setFormatter(_fmt)
_sh = logging.StreamHandler()
_sh.setFormatter(_fmt)
logger.addHandler(_fh)
logger.addHandler(_sh)


# ============================================================
# BLOC 1 - EXTRACTION : simulation des 3 systemes sources
# ============================================================
# Les 3 fichiers source sont generes une seule fois depuis le CSV
# consolide de reference pour simuler les flux en provenance de
# Bloomberg, Murex et Refinitiv. Chaque extraction utilise les
# parametres d'import robustes recommandes par le cours.

def _materialize_sources_if_needed() -> None:
    """Cree les fichiers source (csv/sql/json) depuis le raw consolide."""
    if (os.path.exists(BLOOMBERG_CSV)
            and os.path.exists(MUREX_SQLITE)
            and os.path.exists(REFINITIV_JSON)):
        return

    logger.info("Materialisation des 3 fichiers sources depuis le raw consolide")
    raw = pd.read_csv(RAW_CSV, dtype=str, keep_default_na=False, na_values=[])

    bloomberg_cols = ["trade_id", "isin", "price", "bid", "ask",
                      "mid_price", "volume_j", "volatility_30d"]
    murex_cols = ["trade_id", "counterparty_id", "trade_date", "settlement_date",
                  "asset_class", "notional_eur", "quantity", "trader_id"]
    refinitiv_cols = ["trade_id", "counterparty_id", "counterparty_name",
                      "credit_rating", "default_flag", "sector", "country_risk"]

    # Bloomberg -> CSV avec separateur ';', decimal ',' pour rendre l'import
    # non trivial et illustrer les parametres (sep, decimal, encoding, na_values).
    bl = raw[bloomberg_cols].copy()
    for c in ["price", "bid", "ask", "mid_price", "volatility_30d"]:
        bl[c] = bl[c].astype(str).str.replace(".", ",", regex=False)
    bl.to_csv(BLOOMBERG_CSV, sep=";", index=False, encoding="utf-8")

    # Murex -> SQLite (simulation d'un export base interne).
    mx = raw[murex_cols].copy()
    if os.path.exists(MUREX_SQLITE):
        os.remove(MUREX_SQLITE)
    with sqlite3.connect(MUREX_SQLITE) as conn:
        mx.to_sql("trades", conn, index=False)

    # Refinitiv -> JSON imbrique par contrepartie (necessitera json_normalize).
    rf = raw[refinitiv_cols].copy()
    records = []
    for (cp_id,), grp in rf.groupby(["counterparty_id"], dropna=False):
        trades = grp[["trade_id", "default_flag"]].to_dict(orient="records")
        ref = grp.iloc[0]
        records.append({
            "counterparty": {
                "id": cp_id,
                "name": ref["counterparty_name"],
                "sector": ref["sector"],
                "country_risk": ref["country_risk"],
                "credit_rating": ref["credit_rating"],
            },
            "trades": trades,
        })
    with open(REFINITIV_JSON, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)


def extract_bloomberg_csv() -> pd.DataFrame:
    """Bloomberg : CSV ';' decimal ',' - sentinelles traitees des l'import."""
    df = pd.read_csv(
        BLOOMBERG_CSV,
        sep=";",
        decimal=",",
        encoding="utf-8",
        na_values=SENTINEL_STRINGS,
        keep_default_na=True,
        low_memory=False,
    )
    df["source_system"] = "Bloomberg"
    logger.info(f"[EXTRACT Bloomberg] {df.shape[0]} lignes, {df.shape[1]} colonnes")
    return df


def extract_murex_sql() -> pd.DataFrame:
    """Murex : requete SQLite typee (parametre de type preserve)."""
    with sqlite3.connect(MUREX_SQLITE) as conn:
        df = pd.read_sql_query("SELECT * FROM trades", conn)
    # Les sentinelles ne sont pas encore neutralisees ici : on le fera
    # a l'etape 1 du DataCleaner, de facon uniforme sur tout le dataset.
    df["source_system"] = "Murex"
    logger.info(f"[EXTRACT Murex] {df.shape[0]} lignes, {df.shape[1]} colonnes")
    return df


def extract_refinitiv_json() -> pd.DataFrame:
    """Refinitiv : JSON imbrique - a plat via pd.json_normalize."""
    with open(REFINITIV_JSON, "r", encoding="utf-8") as f:
        raw = json.load(f)
    df = pd.json_normalize(
        raw,
        record_path="trades",
        meta=[["counterparty", "id"], ["counterparty", "name"],
              ["counterparty", "sector"], ["counterparty", "country_risk"],
              ["counterparty", "credit_rating"]],
        sep="_",
    )
    df = df.rename(columns={
        "counterparty_id": "counterparty_id",
        "counterparty_name": "counterparty_name",
        "counterparty_sector": "sector",
        "counterparty_country_risk": "country_risk",
        "counterparty_credit_rating": "credit_rating",
    })
    df["source_system"] = "Refinitiv"
    logger.info(f"[EXTRACT Refinitiv] {df.shape[0]} lignes, {df.shape[1]} colonnes")
    return df


def consolidate(bloomberg: pd.DataFrame,
                murex: pd.DataFrame,
                refinitiv: pd.DataFrame) -> pd.DataFrame:
    """Merge 3 sources sur trade_id en conservant la tracabilite de la source."""
    # On conserve le marqueur d'origine par colonne via COLUMN_LINEAGE.
    # On merge sur trade_id (cle metier commune aux 3 systemes).
    bl = bloomberg.drop(columns=["source_system"])
    mx = murex.drop(columns=["source_system"])
    rf = refinitiv.drop(columns=["source_system"])

    df = mx.merge(bl, on="trade_id", how="outer", suffixes=("", "_bb"))
    df = df.merge(rf, on=["trade_id", "counterparty_id"], how="outer",
                  suffixes=("", "_rf"))

    # Colonne sources : liste des systemes ayant alimente la ligne.
    df["sources"] = "Murex|Bloomberg|Refinitiv"
    logger.info(f"[CONSOLIDATE] {df.shape[0]} lignes, {df.shape[1]} colonnes")
    return df


# ============================================================
# BLOC 2 - DataCleaner : classe chainee, loggee, traceable
# ============================================================

@dataclass
class StepTrace:
    name: str
    rows_before: int
    rows_after: int
    details: Dict = field(default_factory=dict)


class DataCleaner:
    """Pipeline de nettoyage oriente regles metier.

    Chaque step_* :
      - modifie self.df (copie de travail, le raw est immuable)
      - logge nb de lignes / modifications
      - enregistre un StepTrace pour le rapport de qualite
    """

    SENTINEL_NUMERIC = {
        "country_risk": [99999, -1],
        "volatility_30d": [0.0, 99999],
    }
    ASSET_CLASS_MAP = {
        "equity": "equity", "eq": "equity", "equities": "equity", "stock": "equity",
        "bond": "bond", "bonds": "bond", "fi": "bond", "fixed income": "bond",
        "fixedincome": "bond", "oblig": "bond",
        "derivative": "derivative", "deriv": "derivative", "derivatives": "derivative",
        "opt": "derivative", "option": "derivative", "fut": "derivative",
        "future": "derivative", "swap": "derivative",
        "fx": "fx", "forex": "fx", "currency": "fx", "ccy": "fx",
    }
    VALID_RATINGS = {"AAA", "AA", "A", "BBB", "BB", "B", "CCC", "D"}
    INVESTMENT_GRADE = {"AAA", "AA", "A"}

    def __init__(self, df: pd.DataFrame, salt: str):
        self.raw = df.copy(deep=True)       # reference immuable
        self.df = df.copy(deep=True)        # copie de travail
        self.salt = salt
        self.traces: List[StepTrace] = []
        self.column_lineage = dict(COLUMN_LINEAGE)
        self.quality_before = self._snapshot_quality(self.raw)

    # ---------- helpers ----------
    @staticmethod
    def _snapshot_quality(df: pd.DataFrame) -> Dict:
        n_rows, n_cols = df.shape
        n_cells = max(n_rows * n_cols, 1)
        n_nan = int(df.isna().sum().sum())
        dup_trade = int(df["trade_id"].duplicated().sum()) if "trade_id" in df.columns else 0
        return {
            "rows": n_rows,
            "cols": n_cols,
            "missing_cells": n_nan,
            "completeness": round(1 - n_nan / n_cells, 4),
            "duplicate_trade_ids": dup_trade,
        }

    def _log_step(self, name: str, before: int, details: Dict) -> None:
        after = len(self.df)
        self.traces.append(StepTrace(name, before, after, details))
        diff = before - after
        extras = " | ".join(f"{k}={v}" for k, v in details.items())
        logger.info(f"[{name}] {before} -> {after} ({diff:+d}) {extras}")

    # ---------- step 1 : sentinelles ----------
    def step_replace_sentinels(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        # Sentinelles textuelles uniformes sur tout type object.
        obj_cols = self.df.select_dtypes(include="object").columns
        for c in obj_cols:
            s = self.df[c].astype(str).str.strip()
            mask = s.isin(SENTINEL_STRINGS) | s.str.lower().isin(
                [x.lower() for x in SENTINEL_STRINGS])
            details[c] = int(mask.sum())
            self.df.loc[mask, c] = np.nan

        # Sentinelles numeriques connues (voir rapport d'anomalies).
        for col, values in self.SENTINEL_NUMERIC.items():
            if col in self.df.columns:
                s = pd.to_numeric(self.df[col], errors="coerce")
                mask = s.isin(values)
                details[f"{col}_num"] = int(mask.sum())
                self.df.loc[mask, col] = np.nan

        total = int(self.df.isna().sum().sum())
        self._log_step("01_sentinelles", before,
                       {"nan_total": total, "replaced": sum(details.values())})
        return self

    # ---------- step 2 : doublons trade_id, keep latest ----------
    def step_remove_duplicates(self) -> "DataCleaner":
        before = len(self.df)
        exact = int(self.df.duplicated().sum())
        self.df = self.df.drop_duplicates()

        # On trie par recence pour garantir que drop_duplicates conserve
        # la ligne la plus recente (source = Murex, cle = trade_id).
        tmp_td = pd.to_datetime(self.df.get("trade_date"), errors="coerce")
        tmp_sd = pd.to_datetime(self.df.get("settlement_date"), errors="coerce")
        self.df = self.df.assign(_td=tmp_td, _sd=tmp_sd)
        self.df = self.df.sort_values(["_td", "_sd"], na_position="first")

        dup_tid = int(self.df["trade_id"].duplicated().sum())
        self.df = self.df.drop_duplicates(subset="trade_id", keep="last")
        self.df = self.df.drop(columns=["_td", "_sd"]).reset_index(drop=True)

        self._log_step("02_doublons", before,
                       {"exact": exact, "trade_id_dupes": dup_tid})
        return self

    # ---------- step 3 : typage ----------
    def step_cast_types(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        for c in ["trade_date", "settlement_date"]:
            if c in self.df.columns:
                self.df[c] = pd.to_datetime(self.df[c], errors="coerce")
                details[c] = int(self.df[c].isna().sum())

        num_cols = ["bid", "ask", "mid_price", "price", "notional_eur",
                    "quantity", "volume_j", "volatility_30d", "country_risk",
                    "default_flag"]
        for c in num_cols:
            if c in self.df.columns:
                self.df[c] = pd.to_numeric(self.df[c], errors="coerce")
                details[c] = int(self.df[c].isna().sum())

        for c in ["asset_class", "credit_rating", "sector"]:
            if c in self.df.columns:
                self.df[c] = self.df[c].astype("string").str.strip()

        self._log_step("03_types", before, details)
        return self

    # ---------- step 4 : normalisation asset_class ----------
    def step_normalize_asset_class(self) -> "DataCleaner":
        before = len(self.df)
        if "asset_class" not in self.df.columns:
            self._log_step("04_asset_class", before, {})
            return self
        raw = self.df["asset_class"].astype("string").str.lower().str.strip()
        mapped = raw.map(self.ASSET_CLASS_MAP)
        non_mapped = int((raw.notna() & mapped.isna()).sum())
        self.df["asset_class"] = mapped
        distinct = sorted([str(x) for x in mapped.dropna().unique()])
        self._log_step("04_asset_class", before,
                       {"non_mapped_to_nan": non_mapped, "distinct": distinct})
        return self

    # ---------- step 5 : incoherences structurelles ----------
    def step_fix_structural_rules(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        # 5a - settlement_date < trade_date -> on force T+2 jours calendaires.
        # Justification : le reglement ne peut physiquement pas preceder le trade ;
        # T+2 est la regle par defaut sur equity/bond/fx cash.
        if {"trade_date", "settlement_date"}.issubset(self.df.columns):
            mask = self.df["settlement_date"] < self.df["trade_date"]
            details["settlement_before_trade"] = int(mask.sum())
            self.df.loc[mask, "settlement_date"] = (
                self.df.loc[mask, "trade_date"] + pd.Timedelta(days=2))

        # 5b - bid > ask -> inversion (swap) pour preserver l'info.
        if {"bid", "ask"}.issubset(self.df.columns):
            mask = self.df["bid"] > self.df["ask"]
            details["bid_gt_ask"] = int(mask.sum())
            bid_old = self.df.loc[mask, "bid"].copy()
            self.df.loc[mask, "bid"] = self.df.loc[mask, "ask"]
            self.df.loc[mask, "ask"] = bid_old

        # 5c - mid_price incoherent -> recalcul systematique.
        if {"bid", "ask", "mid_price"}.issubset(self.df.columns):
            expected = (self.df["bid"] + self.df["ask"]) / 2
            tol = expected.abs() * 0.01
            incoherent = (self.df["mid_price"] - expected).abs() > tol
            details["mid_price_recomputed"] = int(incoherent.fillna(False).sum())
            self.df["mid_price"] = expected

        # 5d - price hors [bid*0.995, ask*1.005] -> clip sur la fourchette.
        # Justification : un prix d'execution hors spread est operationnellement
        # impossible ; clipping conserve l'ordre de grandeur sans perdre la ligne.
        if {"price", "bid", "ask"}.issubset(self.df.columns):
            lo = self.df["bid"] * 0.995
            hi = self.df["ask"] * 1.005
            mask = (self.df["price"] < lo) | (self.df["price"] > hi)
            details["price_out_of_range"] = int(mask.fillna(False).sum())
            self.df["price"] = self.df["price"].clip(lower=lo, upper=hi)

        # 5e - notional negatif -> abs() + flag short.
        if "notional_eur" in self.df.columns:
            mask = self.df["notional_eur"] < 0
            details["notional_negative"] = int(mask.sum())
            self.df["is_short"] = mask.astype(int)
            self.df.loc[mask, "notional_eur"] = self.df.loc[mask, "notional_eur"].abs()

        # 5f - credit_rating AAA/AA/A avec default_flag = 1 -> rating force a D.
        # Justification : un defaut observe prime sur la notation agence (source
        # de verite = comportement reel de paiement), et on garde default_flag = 1.
        if {"credit_rating", "default_flag"}.issubset(self.df.columns):
            mask = (self.df["default_flag"] == 1) & (
                self.df["credit_rating"].isin(self.INVESTMENT_GRADE))
            details["rating_default_contradiction"] = int(mask.sum())
            self.df.loc[mask, "credit_rating"] = "D"

        self._log_step("05_structural", before, details)
        return self

    # ---------- step 6 : regles metier sur plages ----------
    def step_business_ranges(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        rules = {
            "country_risk": (0, 100),
            "volatility_30d": (0.1, 200),
        }
        for col, (lo, hi) in rules.items():
            if col in self.df.columns:
                mask = (self.df[col] < lo) | (self.df[col] > hi)
                details[f"{col}_out"] = int(mask.fillna(False).sum())
                # Mise a NaN : l'etape 8 decide l'imputation ; on prefere NaN
                # a la suppression pour ne pas perdre d'autres colonnes valides.
                self.df.loc[mask, col] = np.nan

        if "default_flag" in self.df.columns:
            mask = ~self.df["default_flag"].isin([0, 1])
            details["default_flag_invalid"] = int(mask.fillna(False).sum())
            self.df.loc[mask, "default_flag"] = np.nan

        if "quantity" in self.df.columns:
            mask = self.df["quantity"] <= 0
            details["quantity_non_positive"] = int(mask.fillna(False).sum())
            self.df.loc[mask, "quantity"] = np.nan

        self._log_step("06_business_ranges", before, details)
        return self

    # ---------- step 7 : outliers IQR + Isolation Forest ----------
    def step_outliers(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        # IQR univarie : winsorisation (cap) plutot que suppression,
        # parce qu'un notional extreme peut etre reel (gros fonds) et
        # sa preservation compte pour le calcul d'exposition au risque.
        iqr_cols = ["notional_eur", "volatility_30d", "volume_j"]
        for c in iqr_cols:
            if c not in self.df.columns:
                continue
            s = self.df[c]
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            mask = (s < lo) | (s > hi)
            details[f"iqr_{c}"] = int(mask.fillna(False).sum())
            self.df[c] = s.clip(lower=lo, upper=hi)
            # boxplot avant traitement (sur la distribution post-clip pour
            # l'archivage ; un boxplot du brut aurait ete trompeur apres les
            # etapes precedentes).
            try:
                fig, ax = plt.subplots(figsize=(4, 2.5))
                ax.boxplot(s.dropna(), vert=False)
                ax.set_title(f"boxplot {c}")
                fig.tight_layout()
                fig.savefig(os.path.join(REPORTS_DIR, f"boxplot_{c}.png"), dpi=80)
                plt.close(fig)
            except Exception:
                pass

        # Isolation Forest multivarie : ne supprime pas, FLAG uniquement.
        # Le Risk Officer revoit manuellement (cf rapport d'anomalies N3).
        mv_cols = [c for c in ["price", "volume_j", "volatility_30d", "notional_eur"]
                   if c in self.df.columns]
        X = self.df[mv_cols].copy()
        mask_full = X.notna().all(axis=1)
        if mask_full.sum() > 20:
            iso = IsolationForest(contamination=0.02, random_state=42)
            pred = iso.fit_predict(X.loc[mask_full])
            flag = pd.Series(0, index=self.df.index)
            flag.loc[mask_full.index[mask_full]] = (pred == -1).astype(int)
            self.df["is_anomaly_multivariate"] = flag.values
            details["iforest_flagged"] = int(flag.sum())
        else:
            self.df["is_anomaly_multivariate"] = 0
            details["iforest_flagged"] = 0

        self._log_step("07_outliers", before, details)
        return self

    # ---------- step 8 : missing values par colonne ----------
    def step_handle_missing(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        def impute_median_group(col: str, by: List[str]):
            if col not in self.df.columns:
                return 0
            existing_by = [b for b in by if b in self.df.columns]
            miss_before = int(self.df[col].isna().sum())
            if miss_before == 0:
                return 0
            self.df[f"{col}_was_missing"] = self.df[col].isna().astype(int)
            if existing_by:
                grp_med = self.df.groupby(existing_by)[col].transform("median")
                self.df[col] = self.df[col].fillna(grp_med)
            self.df[col] = self.df[col].fillna(self.df[col].median())
            return miss_before

        def impute_mode_group(col: str, by: List[str], fallback="UNKNOWN"):
            if col not in self.df.columns:
                return 0
            existing_by = [b for b in by if b in self.df.columns]
            miss_before = int(self.df[col].isna().sum())
            if miss_before == 0:
                return 0
            self.df[f"{col}_was_missing"] = self.df[col].isna().astype(int)
            if existing_by:
                def _mode(x):
                    m = x.mode(dropna=True)
                    return m.iloc[0] if len(m) else np.nan
                grp_mode = self.df.groupby(existing_by)[col].transform(_mode)
                self.df[col] = self.df[col].fillna(grp_mode)
            global_mode = self.df[col].mode(dropna=True)
            if len(global_mode):
                self.df[col] = self.df[col].fillna(global_mode.iloc[0])
            self.df[col] = self.df[col].fillna(fallback)
            return miss_before

        # Low missingness (mediane/mode directs)
        details["bid"] = impute_median_group("bid", ["asset_class"])
        details["ask"] = impute_median_group("ask", ["asset_class"])
        details["mid_price"] = impute_median_group("mid_price", ["asset_class"])
        details["price"] = impute_median_group("price", ["asset_class"])
        details["notional_eur"] = impute_median_group("notional_eur", ["asset_class"])
        details["quantity"] = impute_median_group("quantity", ["asset_class"])
        details["volume_j"] = impute_median_group("volume_j", ["asset_class"])

        # Medium missingness : impute + flag (justifie metier)
        details["volatility_30d"] = impute_median_group(
            "volatility_30d", ["asset_class", "sector"])
        details["country_risk"] = impute_median_group(
            "country_risk", ["sector"])
        details["credit_rating"] = impute_mode_group(
            "credit_rating", ["counterparty_id"], fallback="UNKNOWN")
        details["sector"] = impute_mode_group(
            "sector", ["counterparty_id"], fallback="UNKNOWN")
        details["default_flag"] = impute_mode_group(
            "default_flag", ["counterparty_id"], fallback=0)

        # trade_id NaN : on ne peut pas inventer une cle metier -> drop.
        if "trade_id" in self.df.columns:
            mask = self.df["trade_id"].isna()
            details["trade_id_dropped"] = int(mask.sum())
            self.df = self.df.loc[~mask].reset_index(drop=True)

        # settlement_date NaT : T+2 calendaire depuis trade_date si dispo.
        if {"trade_date", "settlement_date"}.issubset(self.df.columns):
            mask = self.df["settlement_date"].isna() & self.df["trade_date"].notna()
            details["settlement_date_recomputed"] = int(mask.sum())
            self.df.loc[mask, "settlement_date"] = (
                self.df.loc[mask, "trade_date"] + pd.Timedelta(days=2))

        self._log_step("08_missing", before, details)
        return self

    # ---------- step 8b : reapplication des regles apres imputation ----------
    def step_finalize_structural(self) -> "DataCleaner":
        """Re-applique les invariants marche apres imputation (bid/ask/price/mid)."""
        before = len(self.df)
        details = {}

        if {"bid", "ask"}.issubset(self.df.columns):
            # bid < ask (swap si necessaire apres imputation)
            mask = self.df["bid"] > self.df["ask"]
            details["bid_gt_ask_after_impute"] = int(mask.sum())
            bid_old = self.df.loc[mask, "bid"].copy()
            self.df.loc[mask, "bid"] = self.df.loc[mask, "ask"]
            self.df.loc[mask, "ask"] = bid_old

        if {"bid", "ask", "mid_price"}.issubset(self.df.columns):
            self.df["mid_price"] = (self.df["bid"] + self.df["ask"]) / 2

        if {"price", "bid", "ask"}.issubset(self.df.columns):
            lo = self.df["bid"] * 0.995
            hi = self.df["ask"] * 1.005
            mask = (self.df["price"] < lo) | (self.df["price"] > hi)
            details["price_reclipped"] = int(mask.fillna(False).sum())
            self.df["price"] = self.df["price"].clip(lower=lo, upper=hi)

        self._log_step("08b_finalize", before, details)
        return self

    # ---------- step 9 : pseudonymisation RGPD ----------
    def step_pseudonymize(self) -> "DataCleaner":
        before = len(self.df)
        details = {}

        pii_cols = ["counterparty_name", "trader_id"]

        def _hash(v):
            if pd.isna(v):
                return np.nan
            h = hashlib.sha256((self.salt + str(v)).encode("utf-8")).hexdigest()
            return h[:16]

        for c in pii_cols:
            if c in self.df.columns:
                self.df[f"{c}_hash"] = self.df[c].map(_hash)
                self.df = self.df.drop(columns=[c])
                details[c] = "hashed_and_dropped"

        self._log_step("09_pseudonymisation", before, details)
        return self

    # ---------- step 10 : rapport de qualite ----------
    def generate_quality_report(self) -> Dict:
        after = self._snapshot_quality(self.df)
        before = self.quality_before

        completeness = after["completeness"]
        unicity = 1 - (after["duplicate_trade_ids"] / max(after["rows"], 1))
        dqs = round((completeness * 0.6 + unicity * 0.4) * 100, 2)

        report = {
            "before": before,
            "after": after,
            "data_quality_score": dqs,
            "steps": [
                {"name": t.name, "rows_before": t.rows_before,
                 "rows_after": t.rows_after, "details": t.details}
                for t in self.traces
            ],
            "column_lineage": self.column_lineage,
        }
        with open(QUALITY_REPORT, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str, ensure_ascii=False)
        logger.info(f"[QUALITY] completeness {before['completeness']} -> "
                    f"{after['completeness']} | DQS = {dqs}")
        return report

    # ---------- orchestration ----------
    def run(self) -> pd.DataFrame:
        (self.step_replace_sentinels()
             .step_remove_duplicates()
             .step_cast_types()
             .step_normalize_asset_class()
             .step_fix_structural_rules()
             .step_business_ranges()
             .step_outliers()
             .step_handle_missing()
             .step_finalize_structural()
             .step_pseudonymize())
        self.generate_quality_report()
        return self.df


# ============================================================
# BLOC 3 - Main
# ============================================================

def main() -> None:
    logger.info("=" * 60)
    logger.info("TRADECLEANSE - Pipeline Livrable 2")
    logger.info("=" * 60)

    _materialize_sources_if_needed()

    bloomberg = extract_bloomberg_csv()
    murex = extract_murex_sql()
    refinitiv = extract_refinitiv_json()

    df = consolidate(bloomberg, murex, refinitiv)

    salt = os.environ.get("CLEANSE_SALT", "default_salt_dev")
    cleaner = DataCleaner(df, salt=salt)
    clean_df = cleaner.run()

    clean_df.to_csv(CLEAN_CSV, index=False)
    logger.info(f"Dataset nettoye sauvegarde : {CLEAN_CSV}")
    logger.info(f"Shape finale : {clean_df.shape}")
    print(f"Shape finale : {clean_df.shape}")
    print(f"Data Quality Score : {cleaner.generate_quality_report()['data_quality_score']}")


if __name__ == "__main__":
    main()
