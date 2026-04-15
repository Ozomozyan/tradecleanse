# ============================================================
# TRADECLEANSE - LIVRABLE 3 : Validation Great Expectations
# DCLE821 - QuantAxis Capital
# ============================================================
# Objectif : prouver que le dataset nettoye respecte toutes les
# regles metier du brief. 14+ expectations sur tradecleanse_clean.csv
# avec rapport HTML (Data Docs) et resume JSON.
# ============================================================

import json
import os
import re
import shutil
import warnings

import numpy as np
import pandas as pd
import great_expectations as gx
from great_expectations.data_context import FileDataContext

warnings.filterwarnings("ignore")

# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CLEAN_CSV = os.path.join(DATA_DIR, "tradecleanse_clean.csv")
GE_DIR = os.path.join(BASE_DIR, "gx")  # FileDataContext.create utilise "gx/"
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
SUMMARY_JSON = os.path.join(REPORTS_DIR, "validation_summary.json")
os.makedirs(REPORTS_DIR, exist_ok=True)

SUITE_NAME = "tradecleanse_suite"
ASSET_NAME = "tradecleanse_clean"
DATASOURCE_NAME = "tradecleanse_pandas"
CHECKPOINT_NAME = "tradecleanse_checkpoint"

ALLOWED_ASSET_CLASS = ["equity", "bond", "derivative", "fx"]
ALLOWED_RATINGS = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "D", "UNKNOWN"]
REQUIRED_COLUMNS = [
    "trade_id", "counterparty_id", "isin", "trade_date",
    "asset_class", "price", "quantity", "default_flag",
]
ISIN_REGEX = r"^[A-Za-z]{2}[A-Za-z0-9]{10}$"


# ------------------------------------------------------------
# 1. Charger le dataset nettoye et enrichir avec des drapeaux
# ------------------------------------------------------------
# Les regles metier impliquant plusieurs colonnes (bid/ask/price,
# mid_price, rating/default) sont materialisees en colonnes
# booleennes ephemeres utilisees UNIQUEMENT pour la validation.

def load_and_augment(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["trade_date", "settlement_date"],
                     low_memory=False)

    df["_settlement_ge_trade"] = df["settlement_date"] >= df["trade_date"]

    # Tolerance 1e-6 relatif pour absorber le bruit de round-trip CSV
    # (le clipping en pipeline pousse price a exactement ask*1.005, et la
    # relecture CSV peut donner un dernier bit en dessus/dessous).
    eps = 1e-6
    lo = df["bid"] * 0.995 * (1 - eps)
    hi = df["ask"] * 1.005 * (1 + eps)
    df["_price_in_range"] = (df["price"] >= lo) & (df["price"] <= hi)

    expected_mid = (df["bid"] + df["ask"]) / 2
    tol = expected_mid.abs() * 0.001
    df["_mid_price_coherent"] = (df["mid_price"] - expected_mid).abs() <= tol

    invest_grade = {"AAA", "AA", "A"}
    df["_no_rating_default_contradiction"] = ~(
        df["credit_rating"].isin(invest_grade) & (df["default_flag"] == 1))

    df["_isin_valid"] = df["isin"].astype(str).str.match(ISIN_REGEX, na=False)

    return df


# ------------------------------------------------------------
# 2. Creer le contexte GE (filesystem) et enregistrer la suite
# ------------------------------------------------------------

def build_context():
    """Cree un FileDataContext persistent pour obtenir des Data Docs HTML."""
    if os.path.isdir(GE_DIR):
        shutil.rmtree(GE_DIR)
    ctx = FileDataContext.create(project_root_dir=BASE_DIR)
    return ctx


def register_datasource(ctx, df: pd.DataFrame):
    ds = ctx.sources.add_or_update_pandas(name=DATASOURCE_NAME)
    asset = ds.add_dataframe_asset(name=ASSET_NAME)
    batch_request = asset.build_batch_request(dataframe=df)
    return batch_request


def define_expectations(validator) -> int:
    """Ajoute 14+ expectations au validator et retourne le compteur."""
    n = 0

    # E1 - unicite cle metier
    validator.expect_column_values_to_be_unique("trade_id"); n += 1

    # E2 - trade_id non null
    validator.expect_column_values_to_not_be_null("trade_id"); n += 1

    # E3 - settlement_date >= trade_date (via drapeau derive)
    validator.expect_column_values_to_be_in_set(
        "_settlement_ge_trade", value_set=[True]); n += 1

    # E4 - bid < ask
    validator.expect_column_pair_values_a_to_be_greater_than_b(
        column_A="ask", column_B="bid", or_equal=False); n += 1

    # E5 - price dans [bid*0.995, ask*1.005]
    validator.expect_column_values_to_be_in_set(
        "_price_in_range", value_set=[True]); n += 1

    # E6 - mid_price coherent avec (bid + ask)/2 (tolerance 0.1%)
    validator.expect_column_values_to_be_in_set(
        "_mid_price_coherent", value_set=[True]); n += 1

    # E7 - asset_class dans le referentiel normalise
    validator.expect_column_values_to_be_in_set(
        "asset_class", value_set=ALLOWED_ASSET_CLASS); n += 1

    # E8 - pas de contradiction rating investissement + default_flag = 1
    validator.expect_column_values_to_be_in_set(
        "_no_rating_default_contradiction", value_set=[True]); n += 1

    # E9 - notional strictement positif
    validator.expect_column_values_to_be_between(
        "notional_eur", min_value=0, strict_min=True); n += 1

    # E10 - country_risk in [0, 100]
    validator.expect_column_values_to_be_between(
        "country_risk", min_value=0, max_value=100); n += 1

    # E11 - ISIN : 12 caracteres
    validator.expect_column_value_lengths_to_equal("isin", value=12); n += 1
    # E11b - ISIN : regex alphanumerique (2 lettres + 10 alnum)
    validator.expect_column_values_to_match_regex("isin", regex=ISIN_REGEX); n += 1

    # E12 - completude > 95% sur colonnes obligatoires
    for col in REQUIRED_COLUMNS:
        validator.expect_column_values_to_not_be_null(col, mostly=0.95); n += 1

    # E13 - default_flag dans {0, 1}
    validator.expect_column_values_to_be_in_set(
        "default_flag", value_set=[0, 1]); n += 1

    # E14 - credit_rating dans l'univers autorise (incl. UNKNOWN post-imputation)
    validator.expect_column_values_to_be_in_set(
        "credit_rating", value_set=ALLOWED_RATINGS); n += 1

    # E15 - volatility_30d in [0.1, 200]
    validator.expect_column_values_to_be_between(
        "volatility_30d", min_value=0.1, max_value=200); n += 1

    # E16 - ISIN via drapeau derive (double check format)
    validator.expect_column_values_to_be_in_set(
        "_isin_valid", value_set=[True]); n += 1

    # E17 - quantity strictement positive
    validator.expect_column_values_to_be_between(
        "quantity", min_value=0, strict_min=True); n += 1

    # E18 - colonnes PII supprimees (non presentes en clair)
    validator.expect_column_to_exist("counterparty_name_hash"); n += 1
    validator.expect_column_to_exist("trader_id_hash"); n += 1

    return n


# ------------------------------------------------------------
# 3. Run + summary
# ------------------------------------------------------------

def summarize(result) -> dict:
    stats = result.get("statistics", {})
    results = result.get("results", [])
    failed = [
        {
            "expectation_type": r["expectation_config"]["expectation_type"],
            "kwargs": {k: v for k, v in r["expectation_config"]["kwargs"].items()
                       if k not in ("batch_id",)},
            "unexpected_count": r["result"].get("unexpected_count"),
            "unexpected_percent": r["result"].get("unexpected_percent"),
        }
        for r in results if not r["success"]
    ]
    return {
        "success": bool(result.get("success", False)),
        "evaluated_expectations": stats.get("evaluated_expectations"),
        "successful_expectations": stats.get("successful_expectations"),
        "unsuccessful_expectations": stats.get("unsuccessful_expectations"),
        "success_percent": stats.get("success_percent"),
        "failed_expectations": failed,
    }


def main():
    print("TRADECLEANSE - Livrable 3 : Great Expectations")
    print("=" * 60)

    df = load_and_augment(CLEAN_CSV)
    print(f"Dataset nettoye charge : {df.shape[0]} lignes x {df.shape[1]} colonnes")

    ctx = build_context()
    batch_request = register_datasource(ctx, df)

    ctx.add_or_update_expectation_suite(expectation_suite_name=SUITE_NAME)
    validator = ctx.get_validator(
        batch_request=batch_request,
        expectation_suite_name=SUITE_NAME,
    )

    n_expectations = define_expectations(validator)
    validator.save_expectation_suite(discard_failed_expectations=False)
    print(f"Suite '{SUITE_NAME}' : {n_expectations} expectations definies")

    checkpoint = ctx.add_or_update_checkpoint(
        name=CHECKPOINT_NAME,
        validator=validator,
    )
    ckpt_result = checkpoint.run()

    # Le CheckpointResult enveloppe les resultats par run_id
    run_results = list(ckpt_result.run_results.values())[0]
    validation_result = run_results["validation_result"]
    summary = summarize(validation_result.to_json_dict())

    ctx.build_data_docs()
    docs_sites = ctx.get_docs_sites_urls()
    summary["data_docs_urls"] = [s["site_url"] for s in docs_sites]

    with open(SUMMARY_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str, ensure_ascii=False)

    print("-" * 60)
    print(f"Expectations evaluees : {summary['evaluated_expectations']}")
    print(f"Reussies              : {summary['successful_expectations']}")
    print(f"Echouees              : {summary['unsuccessful_expectations']}")
    print(f"Taux de reussite      : {summary['success_percent']:.2f}%")
    print(f"Suite globalement OK  : {summary['success']}")
    if summary["failed_expectations"]:
        print("\nExpectations en echec :")
        for f in summary["failed_expectations"]:
            print(f"  - {f['expectation_type']} {f['kwargs']} "
                  f"(unexpected={f['unexpected_count']})")
    print("-" * 60)
    print(f"Data Docs : {summary['data_docs_urls']}")
    print(f"Resume JSON : {SUMMARY_JSON}")


if __name__ == "__main__":
    main()
