
import streamlit as st
import pandas as pd
import altair as alt


# ==========================================
# FORMAT MONEY
# ==========================================

def format_money(value):

    if pd.isna(value):
        return "Not reported"

    return f"${value:,.2f}"


# ==========================================
# DISPLAY SOURCE INFORMATION
# ==========================================

def render_sources(df):

    columns = [
        "Record",
        "hospital_name",
        "hospital_location",
        "reporting_date",
        "source",
        "source_url"
    ]

    columns = [
        col for col in columns
        if col in df.columns
    ]

    with st.expander("View source information"):

        st.dataframe(
            df[columns].rename(columns={
                "hospital_name": "Hospital", "hospital_location": "Reported locations",
                "reporting_date": "Reporting date", "source": "Source file",
                "source_url": "Source URL"
            }),
            hide_index=True,
            use_container_width=True
        )

        st.caption(
            "A source file may represent multiple "
            "physical locations. Prices are not "
            "verified for individual sites."
        )


# ==========================================
# DISPLAY SELF-PAY PRICING
# ==========================================

def render_cash_prices(df, result):

    st.subheader("Published self-pay prices")
    if result.get("setting_note"):
        st.info(result["setting_note"])

    df = df.copy()
    labels = df["billing_class"].astype("string").fillna("").str.strip().str.lower()
    df["Class"] = labels.replace({"": "unreported"}).str.capitalize()
    complete = len(df) == result["record_count"]
    standard = df.loc[df["cash_price_flag"].eq("STANDARD") & df["cash_price"].notna()]
    st.caption("Amounts describe individual published entries. A professional fee can cover "
               "only part of a procedure. Check the setting and modifier before comparing rows. "
               "Do not add these amounts to estimate a bill.")
    if not complete:
        st.warning("This result is incomplete. Price ranges and charts are hidden. "
                   "Narrow the lookup to review the full set.")
    elif standard.empty:
        st.warning("No standard-flagged cash prices are available for a summary.")
    else:
        summary = (standard.groupby("Class", sort=True)
                   .agg(Records=("cash_price", "size"), Files=("source", "nunique"),
                        Low=("cash_price", "min"), High=("cash_price", "max"))
                   .reset_index().rename(columns={"Class": "Billing class"}))
        for column in ("Low", "High"):
            summary[column] = summary[column].map(format_money)
        st.markdown("#### Published amounts by billing class")
        st.dataframe(summary, hide_index=True, use_container_width=True)
        st.caption("Only standard-flagged entries are summarized. A file can appear in "
                   "multiple classes. Unreported means the source left billing class blank.")
    st.markdown("#### Individual pricing records")
    columns = [
        "Record",
        "hospital_name",
        "cash_price",
        "billing_class",
        "modifiers",
        "setting",
        "cash_price_flag",
        "reporting_date",
        "description"
    ]

    st.dataframe(
        df[columns],
        hide_index=True,
        use_container_width=True,

        column_config={
            "hospital_name": "Hospital",
            "cash_price": st.column_config.NumberColumn(
                "Published cash price",
                format="$%.2f"
            ),
            "billing_class": "Billing class",
            "modifiers": "Modifiers",
            "setting": "Setting",
            "cash_price_flag": "Price flag",
            "description": "Published description",
            "reporting_date": "Reporting date"
        }
    )

    if complete and not standard.empty:
        for label, group in standard.groupby("Class", sort=True):
            if len(group) > 30 or len(group) < 2:
                st.caption(f"{label} · {len(group)} standard entries. See the table above.")
                continue
            st.write(f"{label} · published amounts")
            _cash_chart(group.copy())
        st.caption("Chart labels show the record number, setting (OP outpatient, IP inpatient, "
                   "Both shared), modifier if reported, and hospital. Each chart has its own scale.")
    st.info("Published cash prices are not guaranteed patient costs.")
    render_sources(df)


def _cash_chart(chart_df):
    names = chart_df["hospital_name"].fillna("Unnamed facility").astype(str)
    names = names.where(~names.str.isupper(), names.str.title()).replace({
        "Hospital Of Central Connecticut At New Britain D/B/A The Hospital Of Central Connecticut":
            "Hospital of Central CT",
        "The William W Backus Hospital": "Backus Hospital"
    })
    modifiers = chart_df["modifiers"].astype("string").fillna("").str.strip()
    chart_df["Component"] = modifiers.replace("", "Unspecified")
    chart_df["Entry"] = (chart_df["Record"] + " · " +
                         chart_df["setting"].map({"outpatient":"OP", "inpatient":"IP", "both":"Both"}).fillna("?") +
                         " · " + modifiers.map(lambda m: f"{m} · " if m else "") + names)
    base = alt.Chart(chart_df[["Entry", "Component", "cash_price"]]).encode(
        y=alt.Y("Entry:N", sort=chart_df["Entry"].tolist(), title=None,
                axis=alt.Axis(labelLimit=210, labelPadding=8)),
        x=alt.X("cash_price:Q", title="Published self-pay price (USD)",
                scale=alt.Scale(domain=[0, float(chart_df["cash_price"].max()) * 1.32]),
                axis=alt.Axis(format="$,.0f", tickCount=5)),
        tooltip=[alt.Tooltip("Entry:N", title="Entry"),
                 alt.Tooltip("Component:N", title="Modifier"),
                 alt.Tooltip("cash_price:Q", title="Price", format="$,.2f")]
    )
    bars = base.mark_bar(color="#108579", cornerRadiusEnd=4)
    labels = base.mark_text(align="left", dx=5, fontSize=11, fontWeight="bold",
                            color="#108579").encode(text=alt.Text("cash_price:Q", format="$,.2f"))
    chart = (bars + labels).properties(height=max(185, 85 + 28 * len(chart_df)))
    st.altair_chart(chart, use_container_width=True)


def render_negotiated_prices(df, result):

    st.subheader("Published negotiated pricing")

    if len(df) == result["record_count"] == 1:
        row = df.iloc[0]
        st.write(row["hospital_name"])
        a, b = st.columns(2)
        a.metric("Published negotiated rate", format_money(row["negotiated_dollar"]))
        b.metric("Published cash price", format_money(row["cash_price"]))
        st.caption("Historical median allowed amount · " + format_money(row["median_amount"]))
    plans = df[
        ["payer_name", "plan_name"]
    ].drop_duplicates()

    for _, row in plans.iterrows():

        st.markdown(
            f"**Payer:** {row['payer_name']}"
        )

        st.markdown(
            f"**Plan:** {row['plan_name']}"
        )

    columns = [
        "Record",
        "hospital_name",
        "negotiated_dollar",
        "setting",
        "median_amount",
        "cash_price",
        "methodology",
        "pricing_type",
        "billing_class",
        "modifiers",
        "negotiated_price_flag",
        "reporting_date"
    ]

    st.dataframe(
        df[columns],
        hide_index=True,
        use_container_width=True,

        column_config={
            "hospital_name": "Hospital",

            "setting": "Setting",
            "negotiated_dollar":
                st.column_config.NumberColumn(
                    "Negotiated dollar",
                    format="$%.2f"
                ),

            "median_amount":
                st.column_config.NumberColumn(
                    "Historical median",
                    format="$%.2f"
                ),

            "cash_price":
                st.column_config.NumberColumn(
                    "Published cash price",
                    format="$%.2f"
                ),

            "methodology": "Methodology",
            "pricing_type": "Pricing type",
            "billing_class": "Billing class",
            "modifiers": "Modifiers",
            "negotiated_price_flag": "Price flag",
            "reporting_date": "Reporting date"
        }
    )

    # Preserve detailed contractual information.

    with st.expander("Pricing methodology and notes"):

        detail_columns = [
            "Record",
            "hospital_name",
            "billing_code",
            "billing_code_type",
            "setting",
            "description",
            "negotiated_percentage",
            "negotiated_algorithm",
            "methodology",
            "median_amount",
            "percentile_10",
            "percentile_90",
            "allowed_amount_count",
            "additional_generic_notes",
            "additional_payer_notes",
            "footnote"
        ]

        detail_columns = [
            col for col in detail_columns
            if col in df.columns
        ]

        st.dataframe(
            df[detail_columns],
            hide_index=True,
            use_container_width=True
        )

    if df["pricing_type"].isin([
        "MIXED_METHOD",
        "PERCENTAGE_ONLY",
        "ALGORITHM_ONLY",
        "PERCENTAGE_AND_ALGORITHM"
    ]).any():

        st.warning(
            "Some displayed records contain complex "
            "pricing methodologies. Reported dollar "
            "amounts should not be interpreted as "
            "guaranteed standalone rates."
        )

    st.caption(
        "Historical median allowed amounts and "
        "negotiated dollar amounts are different "
        "financial measures."
    )

    st.info(
        "Published negotiated rates cannot determine "
        "patient-specific out-of-pocket costs."
    )

    render_sources(df)


# ==========================================
# MAIN PRICING RENDERER
# ==========================================

from html import escape


def field(row, key, fallback="Not reported"):
    value = row.get(key)
    if pd.isna(value) or not str(value).strip():
        return fallback
    return escape(" ".join(str(value).split()))


def simple_prices(df, result):
    cash = result["kind"] == "cash"
    codes = ", ".join(df["billing_code"].dropna().astype(str).unique())
    title = "Self-pay prices" if cash else "Insurance rates"
    st.subheader(f"{title} · {codes}")
    count, files = result["record_count"], result["source_file_count"]
    st.write(f"{count} {'entry' if count == 1 else 'entries'} from {files} "
             f"source {'file' if files == 1 else 'files'}")
    if result.get("setting_note"):
        st.info(result["setting_note"])
    if cash:
        st.write("Prices may cover only part of your care. Do not add them to estimate your bill.")
    else:
        st.write("The negotiated rate and the historical median are separate amounts. "
                 "Neither tells you what you will owe.")
    if len(df) < count:
        st.warning(f"Showing only {len(df)} of {count} entries. Narrow your question for a smaller set.")
    flag = "cash_price_flag" if cash else "negotiated_price_flag"
    df = df.copy()
    df["group"] = df["billing_class"].astype("string").fillna("").str.strip().str.lower()
    labels = {"facility":"Facility fees", "professional":"Professional fees",
              "":"Billing type not reported", "both":"Facility and professional"}
    notes = {"facility":"Hospital charges may exclude professional fees.",
             "professional":"These charges may cover only a clinician’s services.",
             "":"The file does not specify which type of fee this is."}
    for group, rows in df.sort_values("hospital_name",kind="stable").groupby("group",sort=False):
        label = labels.get(group, "Billing type · "+escape(group))
        parts = [f'<section class="prices"><h3>{label} ({len(rows)})</h3>']
        if group in notes:
            parts.append(f'<p>{notes[group]}</p>')
        for _, row in rows.iterrows():
            num = field(row,"Record")
            name = field(row,"hospital_name","Hospital not reported")
            if name.isupper(): name = name.title()
            setting = field(row,"setting").lower()
            setting = {"both":"Inpatient and outpatient","outpatient":"Outpatient",
                       "inpatient":"Inpatient"}.get(setting,setting.capitalize())
            status = field(row,flag,"Unknown")
            amount = format_money(row.get("cash_price" if cash else "negotiated_dollar"))
            parts.append(f'<article><h4>{name}</h4><p>{setting} · Entry {num}</p>')
            if not cash:
                parts.append(f'<p>{field(row,"payer_name")} · {field(row,"plan_name")}</p>')
                if field(row,"pricing_type") in ("MIXED_METHOD","PERCENTAGE_ONLY","ALGORITHM_ONLY","PERCENTAGE_AND_ALGORITHM"):
                    parts.append('<p><strong>Additional pricing rules apply. Check the details below.</strong></p>')
            if status != "STANDARD":
                parts.append(f'<p><strong>Review this entry · {status}</strong></p>')
            kind = "Published cash price" if cash else "Negotiated dollar amount"
            parts.append(f'<p>{kind}</p><strong class="amount">{amount}</strong>')
            sites = [v.strip() for v in field(row,"hospital_location","").split("|") if v.strip()]
            if len(sites) > 1:
                parts.append('<p class="site-note"><strong>Multiple locations</strong> · '
                             + ' / '.join(sites) + '. Confirm the price at your site.</p>')
            if not cash:
                parts.append(f'<p>Historical median allowed · {format_money(row.get("median_amount"))}</p>')
                parts.append(f'<p>Published cash price · {format_money(row.get("cash_price"))}</p>')
            if field(row,"modifiers",""):
                parts.append(f'<p>Billing modifier · {field(row,"modifiers")}</p>')
            parts.append(f'<details><summary>Details and source · {num}</summary><dl>')
            fields = [("Description","description"),("Code","billing_code"),("Billing class","billing_class"),
                      ("Price flag",flag),("Reporting date","reporting_date")]
            if not cash:
                fields += [("Method","methodology"),("Pricing type","pricing_type"),
                           ("Percentage as reported","negotiated_percentage"),("Formula","negotiated_algorithm"),
                           ("Historical count","allowed_amount_count"),("10th percentile","percentile_10"),
                           ("90th percentile","percentile_90"),("Notes","additional_generic_notes"),
                           ("Plan notes","additional_payer_notes"),("Footnote","footnote")]
            fields += [("Reported locations","hospital_location"),("Source file","source"),("Source address","source_url")]
            for title,key in fields:
                if key == "source_url" and not field(row,key,""):
                    continue
                parts.append(f'<dt>{title}</dt><dd>{field(row,key)}</dd>')
            parts.append('</dl></details></article>')
        st.markdown("".join(parts)+"</section>",unsafe_allow_html=True)


def render_pricing_result(result):

    df = result["data"].copy()

    if df.empty:
        st.info("No matching pricing records.")
        return

    if result["kind"] == "cash":

        df = df.sort_values(
            "cash_price"
        ).reset_index(drop=True)

    else:

        df = df.reset_index(drop=True)

    # Unique identifiers prevent chart aggregation
    # across records belonging to the same hospital.

    df.insert(
        0,
        "Record",
        [
            f"{i:03d}"
            for i in range(1, len(df) + 1)
        ]
    )

    if st.session_state.get("result_view") == "Simple":
        simple_prices(df,result)
        return

    codes = ", ".join(df["billing_code"].dropna().astype(str).unique())
    settings = ", ".join(result.get("source_settings") or df["setting"].dropna().astype(str).unique())
    st.markdown(f"**Billing code {codes}**  ·  {settings.title()}")
    if "both" in settings.lower() and not result.get("setting_note"):
        st.info("Rows labeled ‘both’ apply to inpatient and outpatient settings. "
                "One file may list several amounts for the same code. Compare the setting, "
                "billing class and modifier before interpreting a difference.")
    dates = pd.to_datetime(df["reporting_date"], errors="coerce").dropna()
    if not dates.empty:
        first, last = dates.min().date(), dates.max().date()
        st.caption("Reporting dates in displayed rows · " +
                   (str(first) if first == last else f"{first} to {last}"))
    flag = "cash_price_flag" if result["kind"] == "cash" else "negotiated_price_flag"
    reviews = int(df[flag].fillna("UNKNOWN").ne("STANDARD").sum())
    if reviews:
        st.warning(f"Entries to review · {reviews}. Check the price flag "
                   "and source before comparing amounts.")
    col1, col2 = st.columns(2)

    col1.metric(
        "Pricing records",
        result["record_count"]
    )

    col2.metric(
        "Source files",
        result["source_file_count"]
    )

    if len(df) < result["record_count"]:

        st.caption(
            f"Showing {len(df)} of "
            f"{result['record_count']} records."
        )

    if result["kind"] == "cash":

        render_cash_prices(df, result)

    elif result["kind"] == "negotiated":

        render_negotiated_prices(df, result)
