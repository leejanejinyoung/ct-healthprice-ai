"""Local display demo. No credentials, model calls, or hospital data required."""
import json

import streamlit as st

from medication5 import kind, show_record

# Fields follow the display adapter's source schema.
PLANS = {
    "Plan A · Fixed dollar rate": (6.25, None, None, "Fee schedule", 5.50),
    "Plan B · Multiple fields": (0.72, 72.0, None, "Percent of total billed charges", None),
    "Plan C · Percentage": (None, 55.0, None, "Percent of total billed charges", None),
    "Plan D · Rule": (None, None, "See contract schedule B", "Other", None),
    "Plan E · Historical data only": (None, None, None, None, 4.80),
}

st.set_page_config(page_title="CT HealthPrice AI | Sample records")
st.title("Compare medication pricing methods")
st.info("Fictional examples only. All five plans refer to the same sample hospital entry.")
choice = st.selectbox("Choose a sample plan", list(PLANS), index=1)
st.subheader("Example Hospital · Sample tablet")
st.metric("Hospital self-pay price", "$8.00")
amount, percentage, rule, method, median = PLANS[choice]
style = kind(amount, percentage, rule, method, median)
notes = json.dumps([method, rule, None, None, None])
show_record((style, amount, percentage, median, notes))
st.divider()
st.write("Try another plan. The hospital cash price stays the same. Which plans give enough information to show a fixed negotiated dollar rate?")
with st.expander("Check your answer"):
    st.write("Only Plan A. Plan B includes a dollar field alongside a percentage. The source does not establish a separate fixed rate. Plan E describes past payments.")
