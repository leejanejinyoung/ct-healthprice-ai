import duckdb
import pandas as pd
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "ct_healthprice_ai.duckdb"

def _settings(setting):
    selected = setting.strip().lower()
    if selected not in {"outpatient", "inpatient", "both"}:
        raise ValueError("Expected outpatient, inpatient or both")
    # SQL IN avoids multiplying records even if the caller requests both explicitly.
    return selected, "both"


def classify_negotiated_rates(df):

    df = df.copy()

    dollar = df["negotiated_dollar"].notna()

    percentage = df["negotiated_percentage"].notna()

    algorithm = (
        df["negotiated_algorithm"]
        .fillna("")
        .str.strip()
        .ne("")
    )

    historical = df[
        ["median_amount", "percentile_10", "percentile_90"]
    ].notna().any(axis=1)

    df["pricing_type"] = "UNAVAILABLE"

    df.loc[
        historical,
        "pricing_type"
    ] = "HISTORICAL_ONLY"

    df.loc[
        dollar & ~percentage & ~algorithm,
        "pricing_type"
    ] = "DOLLAR_ONLY"

    df.loc[
        ~dollar & percentage & ~algorithm,
        "pricing_type"
    ] = "PERCENTAGE_ONLY"

    df.loc[
        ~dollar & ~percentage & algorithm,
        "pricing_type"
    ] = "ALGORITHM_ONLY"

    df.loc[
        ~dollar & percentage & algorithm,
        "pricing_type"
    ] = "PERCENTAGE_AND_ALGORITHM"

    df.loc[
        dollar & (percentage | algorithm),
        "pricing_type"
    ] = "MIXED_METHOD"

    return df


# ==========================================
# SUMMARIZE NEGOTIATED PRICING
# ==========================================

def summarize_negotiated_rates(df):

    df = classify_negotiated_rates(df)

    def price_range(series):

        values = series.dropna()

        if values.empty:
            return {
                "minimum": None,
                "maximum": None
            }

        return {
            "minimum": round(float(values.min()), 2),
            "maximum": round(float(values.max()), 2)
        }

    summary = {
        "record_count": len(df),

        "source_file_count": int(
            df["source"].nunique()
        ),

        "records_with_dollar_rates": int(
            df["negotiated_dollar"].notna().sum()
        ),

        "records_with_percentage_rates": int(
            df["negotiated_percentage"].notna().sum()
        ),

        "records_with_median_amounts": int(
            df["median_amount"].notna().sum()
        ),

        "pricing_type_counts": {
            str(key): int(value)
            for key, value in
            df["pricing_type"].value_counts().items()
        },

        "reported_dollar_range": price_range(
            df["negotiated_dollar"]
        ),

        "dollar_only_range": price_range(
            df.loc[
                df["pricing_type"] == "DOLLAR_ONLY",
                "negotiated_dollar"
            ]
        ),

        "historical_median_range": price_range(
            df["median_amount"]
        ),

        "requires_methodology_review": bool(
            df["pricing_type"].isin([
                "MIXED_METHOD",
                "ALGORITHM_ONLY",
                "PERCENTAGE_ONLY",
                "PERCENTAGE_AND_ALGORITHM"
            ]).any()
        )
    }

    summary["records_with_allowed_amount_count"] = int(
        df["allowed_amount_count"].notna().sum()
    )

    summary["records_missing_allowed_amount_count"] = int(
        df["allowed_amount_count"].isna().sum()
    )

    summary["allowed_amount_count_distribution"] = {
        str(key): int(value)
        for key, value in
        df["allowed_amount_count"]
        .dropna()
        .value_counts()
        .items()
    }

    summary["records_missing_billing_class"] = int(
        df["billing_class"]
        .fillna("")
        .str.strip()
        .eq("")
        .sum()
    )

    return summary

def search_procedure(search_text):

    words = search_text.strip().lower().split()

    if not words:
        return pd.DataFrame()

    conditions = " AND ".join(
        ["CONTAINS(LOWER(description), ?)"] * len(words)
    )

    with duckdb.connect(
        str(DB_PATH),
        read_only=True
    ) as con:

        df = con.execute(f"""
            SELECT
                billing_code,
                billing_code_type,
                description,
                hospital_count

            FROM procedure_search_fast

            WHERE {conditions}

            ORDER BY
                hospital_count DESC,
                billing_code_type,
                billing_code,
                description

            LIMIT 50

        """, words).df()

    return df

def summarize_cash_prices(df):

    if df.empty:
        return {
            "record_count": 0,
            "hospital_count": 0
        }

    return {
        "record_count": len(df),
        "source_file_count": int(df["source"].nunique()),
        "minimum_price": round(float(df["cash_price"].min()), 2),
        "maximum_price": round(float(df["cash_price"].max()), 2),
        "price_difference": round(
            float(df["cash_price"].max() -
                  df["cash_price"].min()), 2
        )
    }

def compare_cash_prices(
    billing_code,
    billing_code_type="CPT",
    setting="outpatient"
):

    with duckdb.connect(
        str(DB_PATH),
        read_only=True
    ) as con:

        df = con.execute("""
            SELECT DISTINCT
                h.hospital_name,
                h.hospital_location,
                p.billing_code,
                p.billing_code_type,
                p.description,
                p.setting,
                p.billing_class,
                p.modifiers,
                p.cash_price,
                p.cash_price_flag,
                CAST(h.reporting_date AS VARCHAR)
                    AS reporting_date,
                p.source,
                h.source_url

            FROM procedure_pricing_fast p

            LEFT JOIN vw_hospital_source h
                ON p.source = h.source

            WHERE p.billing_code = ?
                AND p.billing_code_type = ?
                AND p.setting IN (?, ?)
                AND p.cash_price IS NOT NULL

            ORDER BY
                h.hospital_name,
                p.cash_price

        """, [
            billing_code,
            billing_code_type,
            *_settings(setting)
        ]).df()

    return df


# ==========================================
# INSURANCE PLAN SEARCH
# ==========================================

def search_insurance_plans(
    payer_search,
    billing_code,
    billing_code_type="CPT",
    setting="outpatient"
):

    with duckdb.connect(
        str(DB_PATH),
        read_only=True
    ) as con:

        df = con.execute("""
            SELECT
                payer_normalized AS payer_name,
                plan_normalized AS plan_name,

                COUNT(DISTINCT source)
                    AS source_file_count,

                COUNT(DISTINCT source) FILTER (
                    WHERE negotiated_dollar IS NOT NULL
                ) AS files_with_dollar_rates,

                COUNT(DISTINCT source) FILTER (
                    WHERE negotiated_percentage IS NOT NULL
                ) AS files_with_percentage_rates,

                COUNT(DISTINCT source) FILTER (
                    WHERE NULLIF(
                        TRIM(negotiated_algorithm), ''
                    ) IS NOT NULL
                ) AS files_with_algorithm_rates,

                COUNT(DISTINCT source) FILTER (
                    WHERE median_amount IS NOT NULL
                ) AS files_with_median_amounts

            FROM procedure_pricing_fast

            WHERE CONTAINS(payer_normalized, ?)
                AND NULLIF(TRIM(plan_normalized), '') IS NOT NULL
                AND NULLIF(TRIM(payer_normalized), '') IS NOT NULL
                AND billing_code = ?
                AND billing_code_type = ?
                AND setting IN (?, ?)

            GROUP BY
                payer_normalized,
                plan_normalized

            ORDER BY
                source_file_count DESC,
                payer_name,
                plan_name

        """, [
            payer_search.strip().upper(),
            billing_code,
            billing_code_type.strip().upper(),
            *_settings(setting)
        ]).df()

    return df


# ==========================================
# NEGOTIATED PRICING COMPARISON
# ==========================================

def compare_negotiated_rates(
    billing_code,
    payer_name,
    plan_name,
    billing_code_type="CPT",
    setting="outpatient"
):

    with duckdb.connect(
        str(DB_PATH),
        read_only=True
    ) as con:

        df = con.execute("""
            SELECT DISTINCT

                h.hospital_name,
                h.hospital_location,

                p.billing_code,
                p.billing_code_type,
                p.description,

                p.setting,
                p.billing_class,
                p.modifiers,

                p.payer_name,
                p.plan_name,
                p.payer_normalized,
                p.plan_normalized,

                p.gross_charge,
                p.cash_price,

                p.negotiated_dollar,
                p.negotiated_percentage,
                p.negotiated_algorithm,

                p.methodology,

                p.median_amount,
                p.percentile_10,
                p.percentile_90,
                p.allowed_amount_count,

                p.additional_generic_notes,
                p.additional_payer_notes,
                p.footnote,

                CASE
                    WHEN p.negotiated_dollar IS NULL
                        THEN 'MISSING'
                    WHEN p.negotiated_dollar < 0
                        THEN 'NEGATIVE'
                    WHEN p.negotiated_dollar = 0
                        THEN 'ZERO'
                    WHEN p.negotiated_dollar = 0.01
                        THEN 'PENNY'
                    WHEN p.negotiated_dollar >= 1000000
                        THEN 'REVIEW_HIGH'
                    ELSE 'STANDARD'
                END AS negotiated_price_flag,

                CAST(h.reporting_date AS VARCHAR)
                    AS reporting_date,

                p.source,
                h.source_url

            FROM procedure_pricing_fast p

            LEFT JOIN vw_hospital_source h
                ON p.source = h.source

            WHERE p.billing_code = ?
                AND p.billing_code_type = ?
                AND p.setting IN (?, ?)
                AND p.payer_normalized = ?
                AND p.plan_normalized = ?

            ORDER BY
                h.hospital_name,
                p.negotiated_dollar

        """, [
            billing_code,
            billing_code_type.strip().upper(),
            *_settings(setting),
            payer_name.strip().upper(),
            plan_name.strip().upper()
        ]).df()

    return df
