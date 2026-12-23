
import pandas as pd

from query_tools import (
    compare_negotiated_rates,
    classify_negotiated_rates,
    summarize_negotiated_rates
)


def normalize(value):
    return " ".join(str(value).upper().split())


def create_conversation_state():

    return {
        "pending_selection": None,
        "plan_setting": "outpatient",
        "billing_code": None,
        "billing_code_type": None,
        "payer_name": None,
        "plan_name": None,
        "pricing_results": []
    }


# ==========================================
# FORMAT AVAILABLE INSURANCE PLANS
# ==========================================

def format_plan_options(options):

    lines = [
        "I found the following payer-plan combinations:",
        ""
    ]

    for i, option in enumerate(options, start=1):

        lines.append(
            f"{i}. {option['payer_name']} — "
            f"{option['plan_name']}"
        )

    lines.append(
        "\nPlease enter the plan number or exact plan name."
    )

    lines.append(
        "Enter 'cancel' to start a different question."
    )

    return "\n".join(lines)


# ==========================================
# HANDLE INSURANCE SEARCH RESULTS
# ==========================================

def handle_plan_search(df, arguments, state):

    if df.empty:
        return None

    options = (
        df[["payer_name", "plan_name"]]
        .dropna()
        .drop_duplicates()
    )

    options = options[
        options["payer_name"].str.strip().ne("")
        & options["plan_name"].str.strip().ne("")
    ]

    if options.empty:
        return (
            "Matching records were found, but no "
            "identifiable payer-plan combinations "
            "are available."
        )

    options = options.to_dict(orient="records")

    state["billing_code"] = arguments["billing_code"]

    state["billing_code_type"] = arguments[
        "billing_code_type"
    ]

    state["payer_name"] = None
    state["plan_name"] = None

    state["plan_setting"] = arguments.get("setting", "outpatient")
    state["pending_selection"] = options

    return format_plan_options(options)


# ==========================================
# FORMAT VERIFIED PRICING RESULTS
# ==========================================

def format_negotiated_results(df):

    if df.empty:
        return "No matching negotiated pricing records found."

    df = classify_negotiated_rates(df)

    summary = summarize_negotiated_rates(df)

    lines = [
        "Published negotiated pricing",
        "",
        f"Pricing records: {summary['record_count']}",
        f"Source files: {summary['source_file_count']}",
        ""
    ]

    def show(value):

        if pd.isna(value) or str(value).strip() == "":
            return "Not reported"

        return str(value)

    def money(value):

        if pd.isna(value):
            return "Not reported"

        return f"${float(value):,.2f}"

    # Limit displayed records, but not summary calculations
    for _, row in df.head(20).iterrows():

        lines.extend([
            show(row["hospital_name"]),

            f"  Billing code: {show(row['billing_code'])}",

            f"  Payer: {show(row['payer_name'])}",

            f"  Insurance plan: {show(row['plan_name'])}",

            f"  Setting: {show(row['setting'])}",

            f"  Negotiated dollar: "
            f"{money(row['negotiated_dollar'])}",

            f"  Cash price: "
            f"{money(row['cash_price'])}",

            f"  Historical median allowed amount: "
            f"{money(row['median_amount'])}",

            f"  Historical allowed amount count: "
            f"{show(row['allowed_amount_count'])}",

            f"  Negotiated percentage: "
            f"{show(row['negotiated_percentage'])}",

            f"  Negotiated algorithm: "
            f"{show(row['negotiated_algorithm'])}",

            f"  Methodology: {show(row['methodology'])}",

            f"  Pricing type: {show(row['pricing_type'])}",

            f"  Price flag: "
            f"{show(row['negotiated_price_flag'])}",

            f"  Billing class: {show(row['billing_class'])}",

            f"  Modifier: {show(row['modifiers'])}",

            f"  Notes: "
            f"{show(row['additional_generic_notes'])}",

            f"  Payer notes: "
            f"{show(row['additional_payer_notes'])}",

            f"  Footnote: {show(row['footnote'])}",

            f"  Reporting date: "
            f"{show(row['reporting_date'])}",

            f"  Source file: {show(row['source'])}",

            ""
        ])

    if len(df) > 20:
        lines.append(
            f"Showing 20 of {len(df)} pricing records."
        )

    if summary["requires_methodology_review"]:

        lines.append(
            "Some records contain complex pricing "
            "methodologies. Reported dollar amounts "
            "should not be interpreted as guaranteed "
            "standalone rates."
        )

    lines.extend([
        "",
        "These are published hospital pricing records, "
        "not patient-specific out-of-pocket estimates.",

        "Historical allowed amounts are separate "
        "from negotiated dollar amounts.",

        "Source files may represent multiple locations. "
        "Prices are not verified for individual sites."
    ])

    return "\n".join(lines)


# ==========================================
# RESOLVE USER'S INSURANCE PLAN SELECTION
# ==========================================

def resolve_plan_selection(user_input, state):

    options = state["pending_selection"]

    if not options:
        return None

    if normalize(user_input) == "CANCEL":

        state.update(create_conversation_state())

        return "Selection cancelled. Ask a new question."

    selected = None

    # Option 1: User enters a number
    if user_input.strip().isdigit():

        index = int(user_input.strip()) - 1

        if 0 <= index < len(options):
            selected = options[index]

    # Option 2: User enters an exact plan name
    else:

        matches = [
            option for option in options
            if normalize(option["plan_name"])
            == normalize(user_input)
        ]

        if len(matches) == 1:
            selected = matches[0]

    if selected is None:

        return (
            "Please select one of the available plans.\n\n"
            + format_plan_options(options)
        )

    # Python directly retrieves the selected plan
    try:

        df = compare_negotiated_rates(
            billing_code=state["billing_code"],
            billing_code_type=state["billing_code_type"],
            payer_name=selected["payer_name"],
            setting=state.get("plan_setting", "outpatient"),
            plan_name=selected["plan_name"]
        )

        df = classify_negotiated_rates(df)

        answer = format_negotiated_results(df)

        capture_pricing_result(
            state,
            df,
            pricing_kind="negotiated"
        )

    except Exception as exc:

        print("Pricing tool failed", type(exc).__name__)

        return (
            "Unable to retrieve pricing. "
            "Please try the selection again."
        )

    state["payer_name"] = selected["payer_name"]
    state["plan_name"] = selected["plan_name"]

    state["pending_selection"] = None

    return answer

def get_conversation_context(state):

    context = {
        "billing_code": state.get("billing_code"),
        "billing_code_type": state.get("billing_code_type"),
        "payer_name": state.get("payer_name"),
        "plan_name": state.get("plan_name")
    }

    return {
        key: value
        for key, value in context.items()
        if value is not None
    }

def capture_pricing_result(state, df, pricing_kind):

    if df.empty:
        return

    result = {
        "kind": pricing_kind,
        "record_count": len(df),
        "source_file_count": int(
            df["source"].nunique()
        ),
        "source_settings": sorted(df["setting"].dropna().astype(str).unique()),
        "data": df.head(100).copy()
    }

    if pricing_kind == "cash":

        result["minimum_price"] = float(
            df["cash_price"].min()
        )

        result["maximum_price"] = float(
            df["cash_price"].max()
        )

    state.setdefault(
        "pricing_results", []
    ).append(result)