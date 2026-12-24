"""CT HealthPrice AI • Streamlit front end for the Connecticut pilot."""
import csv
import re
from datetime import datetime, timezone
from pathlib import Path
from privacy import NOTICE, contains_identifier
from time import perf_counter

import streamlit as st
import ai_engine
from ai_engine import ask_ai
from conversation import create_conversation_state
from pricing_ui import render_pricing_result

LOG_PATH = Path(__file__).with_name("performance_log.csv")
# Snapshot of the pilot dataset. Update when the hospital files are refreshed.
FILES, LOCATIONS = 17, 22
EXAMPLES = [
    ("Self-pay", "Lumbar MRI", "What are the self-pay prices for a lumbar MRI without contrast?"),
    ("Insurance", "ConnectiCare", "How much does a lumbar MRI without contrast cost with ConnectiCare?"),
    ("Procedure options", "Colonoscopy", "How much does a colonoscopy cost?"),
]


def log_performance(elapsed):
    try:
        with LOG_PATH.open("a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            if file.tell() == 0:
                writer.writerow(["timestamp", "response_time_seconds"])
            writer.writerow([datetime.now(timezone.utc).isoformat(), round(elapsed, 3)])
    except OSError:
        print("Performance log unavailable.")


def new_chat():
    state = st.session_state
    state.active_id = None
    state.draft = dict(messages=[], context=create_conversation_state(), elapsed=None)


def switch_chat(chat_id):
    state = st.session_state
    if chat_id in state.chats:
        state.active_id = chat_id


def delete_chat(chat_id):
    state = st.session_state
    state.chats.pop(chat_id, None)
    if state.active_id == chat_id:
        new_chat()


def chat_title(prompt):
    # Use local labels. Never pass a prompt to Markdown as a link or image.
    for category, name, example in EXAMPLES:
        if prompt.strip().casefold() == example.casefold():
            return name + " · " + category
    title = re.sub(r"[^\w ,.'’+/-]", " ", prompt.replace("_", " "))
    title = " ".join(title.split())
    title = re.sub(r"^(?:how much (?:does|is)|what (?:are|is)(?: the)?|show me) +",
                   "", title, flags=re.I).strip()
    title = title or "Pricing question"
    title = title[:1].upper() + title[1:]
    return title if len(title) <= 47 else title[:46].rstrip() + "…"


def show_history(state):
    st.markdown("#### Conversations")
    st.write("Refreshing this tab clears your conversations.")
    if not state.chats:
        st.caption("Your first question starts a conversation.")
        return
    with st.container(height=265 if len(state.chats) > 5 else None, border=False):
        for cid in reversed(state.chats):
            current = cid == state.active_id
            title = state.chats[cid]["title"]
            st.button(f"{cid} · {title}", key=f"thread_{cid}",
                      type="primary" if current else "secondary",
                      on_click=switch_chat, args=(cid,), use_container_width=True)
    if state.active_id is not None:
        cid = state.active_id
        with st.expander("Delete this conversation"):
            st.caption(f"Remove conversation {cid} from this tab? This cannot be undone.")
            st.button(f"Delete conversation {cid}", key=f"delete_{cid}",
                      on_click=delete_chat, args=(cid,), use_container_width=True)


def render_message(message):
    with st.chat_message(message["role"]):
        if message.get("pricing_results"):
            for result in message["pricing_results"]:
                render_pricing_result(result)
        elif message["role"] == "user" or message["content"].startswith("Published negotiated pricing"):
            st.text(message["content"])
        else:
            st.markdown(message["content"])
        if "elapsed" in message:
            elapsed = message["elapsed"]
            st.caption("Under 0.01 seconds" if elapsed < .01 else f"Response time · {elapsed:.2f} seconds")


st.set_page_config(page_title="CT HealthPrice AI", page_icon="✚", layout="wide")
st.markdown("""
<style>
.main .block-container, [data-testid="stBottom"] .block-container {
    max-width: 1140px; padding-top: 3.5rem;
}
[data-testid="stBottom"] .block-container {padding-top: .7rem}
[data-testid="stSidebar"] .block-container {padding-top:3rem}
.stButton button {border-radius: 9px; min-height: 42px; border-color:#90b6b6}
.stButton button:hover {color:#08776f; border-color:#08776f}
.brand {font-size:1.08rem; font-weight:700; letter-spacing:-.02em}
.mark {display:inline-block; padding:3px 9px; margin-right:7px; color:white;
       background:#08776f; border-radius:9px}
.hero {background:#10384a; border-radius:17px; padding:clamp(22px,4vw,44px);
       color:white; border-bottom:5px solid #41c4ab}
.hero small, .category {font-weight:700; font-size:.76rem; letter-spacing:.115em;
       text-transform:uppercase; color:#90edda}
.hero h1 {font-size:clamp(1.75rem,3.1vw,2.65rem); letter-spacing:-.035em;
          padding:.55rem 0; color:white; line-height:1.13}
.hero p {font-size:1.06rem; margin:0; color:#e1eff4; max-width:650px}
.category {color:#13897e}
@media (prefers-color-scheme:dark){.category{color:#42bba8}}

@media(min-width:641px){
[data-testid="column"]:has(.category) [data-testid="stVerticalBlockBorderWrapper"]:has(.category),
[data-testid="column"]:has(.category) [data-testid="stVerticalBlock"]:has(.category) {
    height:100%;
}
[data-testid="column"]:has(.category) [data-testid="element-container"]:has(.stButton) {
    margin-top:auto;
}}
.stButton button:focus {color:#08776f;border-color:#08776f;box-shadow:0 0 0 2px #67c7b8}
[data-testid="stSidebar"] button[kind="primary"] {
    background:#08776f; color:white; border-color:#08776f; font-weight:600;
}
[data-testid="stSidebar"] button[kind="primary"] p {color:white}
</style>
""", unsafe_allow_html=True)
import medication5 as med
ss = st.session_state
if ss.get("med_view",False):
    if Path("/opt/ct-pilot-login/gateway.py").is_file():
        st.sidebar.markdown('<a href="/logout" target="_self">Sign out</a>',unsafe_allow_html=True)
    med.main()
    st.stop()
if "chats" not in ss:
    ss.chats = {}
    ss.next_id = 1
    new_chat()
cid = ss.active_id
chat = ss.chats[cid] if cid is not None else ss.draft
ctx = chat["context"]
messages = chat["messages"]
response_time = chat["elapsed"]
with st.sidebar:
    st.markdown('<div class="brand"><span class="mark">✚</span>CT HealthPrice AI</div>',
                unsafe_allow_html=True)
    st.write("Connecticut · Research pilot")
    st.button("New conversation", on_click=new_chat, use_container_width=True)
    if Path("/opt/ct-pilot-login/gateway.py").is_file():
        st.markdown('<a href="/logout" target="_self" style="display:block;text-align:center;padding:12px">Sign out</a>', unsafe_allow_html=True)
    show_history(ss)
    if ctx.get("pending_procedure"):
        st.info("Choose a procedure in the chat.")
    elif ctx.get("pending_selection"):
        st.info("Choose a plan in the chat.")
    if not ctx.get("pending_procedure") and ctx.get("billing_code"):
        st.divider()
        st.subheader("Current lookup")
        st.write(ctx.get("billing_code_type") or "Code", ctx["billing_code"])
        for key in ("payer_name", "plan_name"):
            if ctx.get(key):
                st.text(ctx[key])
    st.divider()
    st.subheader("Data coverage")
    st.markdown(f"**{FILES}** source files  \n**{LOCATIONS}** reported locations")
    st.write("One file can cover multiple sites. The pilot covers some Connecticut hospitals.")
    if response_time is not None:
        st.divider()
        st.write("Last response · " + ("under 0.01 s" if response_time < .01
                                        else f"{response_time:.2f} s"))

# Keep controls outside the sidebar so they are discoverable on a phone.
view, size = st.columns([3,2])
with view:
    st.radio("Results view", ["Simple","Detailed"], horizontal=True, key="result_view")
with size:
    large = st.toggle("Large text", key="large_text")
st.markdown("""
<style>
html {font-size:SIZEVALUE}
[data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] p,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
[data-testid="stAppViewContainer"] .stCaption, [data-testid="stSidebar"] .stCaption {
  font-size:1rem;line-height:1.55;color:inherit;opacity:1}
.stButton button,summary,[role="radiogroup"] label,[data-testid="stCheckbox"] label,
[data-testid="stChatInput"] button {min-height:48px;min-width:46px}
.stButton button p, label p, textarea, [data-testid="stText"] {font-size:1rem!important;line-height:1.4}
.stButton button:focus-visible,summary:focus-visible,a:focus-visible,textarea:focus-visible {
  outline:3px solid #13897e!important;outline-offset:3px}
.category {color:#08655f}
.prices {overflow-wrap:anywhere}
.prices h3 {font-size:1.2rem;line-height:1.3;padding:.3rem 0}
.prices .site-note {background:#eaf5f3;color:#134740;padding:.55rem;border-radius:8px}
[data-testid="stText"] {font-family:inherit!important;white-space:pre-wrap;overflow-wrap:anywhere}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {overflow-wrap:anywhere}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p {
 color:var(--text-color,inherit)!important;opacity:1!important}

.prices article {background:#fff;color:#143747;border:1px solid #89aead;border-left:5px solid #08776f;
 border-radius:12px;margin:12px 0;padding:1rem}
.prices article h4 {font-size:1.17rem;line-height:1.35;color:#143747;padding:0;margin:0 0 6px}
.prices article p,.prices dd,.prices dt {color:#183c49;font-size:1rem;line-height:1.45;margin:4px 0}
.prices .amount {color:#075f58;font-size:1.6rem;line-height:1.25;display:block;margin-bottom:8px}
.prices summary {font-weight:650;cursor:pointer;padding:12px 0 0;color:#075f58;border-top:1px solid #aacbc5;margin-top:12px}
.prices dt {font-weight:bold;margin-top:12px}
.prices dl {margin:0}
@media(prefers-color-scheme:dark){.category{color:#86edda}}
@media(max-width:700px){
 .main .block-container,[data-testid="stBottom"] .block-container{padding-left:.85rem;padding-right:.85rem}
 [data-testid="stChatMessage"]{padding:.45rem;gap:.32rem}
 [data-testid="stChatMessageContent"]{min-width:0}
 .prices article{padding:.75rem}
 .hero{padding:1rem}
 .hero h1{font-size:1.65rem}
}
</style>""".replace("SIZEVALUE","125%" if large else "100%"),unsafe_allow_html=True)

st.caption("Some procedure questions and matching records are sent to OpenAI. Leave out personal details.")
st.button("Search hospital medication prices", on_click=med.open_med, use_container_width=True)
selected = None
if not messages:
    st.markdown("""
    <div class="hero"><small>Connecticut &nbsp; / &nbsp; Hospital price transparency</small>
    <h1>Compare hospital prices</h1>
    <p>Look up published self-pay prices and insurance rates by procedure.
    Check the hospital, billing code and source behind each result.</p></div>
    """, unsafe_allow_html=True)
    st.info("Leave out names, birth dates, insurance IDs and other patient details. "
            "Published prices cannot predict your bill.")
else:
    st.write("**CT HealthPrice AI** · Please leave out all personal health information.")
if not messages:
    st.subheader("Try a question")
    st.caption("Select an example to run it, or type your own question below.")
    cards = st.columns(3)
    for i, (category, title, question) in enumerate(EXAMPLES):
        with cards[i], st.container(border=True):
            st.markdown(f'<div class="category">{category}</div>', unsafe_allow_html=True)
            st.markdown(f"#### {title}")
            st.markdown(f'<div style="min-height:5em">{question}</div>', unsafe_allow_html=True)
            if st.button(f"Ask about {title}", key=f"example_{i}", use_container_width=True):
                selected = question
    with st.expander("How to read the results"):
        st.write("A cash price is the hospital’s published self-pay amount. "
                 "A negotiated rate applies to a payer and plan. A historical median "
                 "summarizes previously allowed amounts.")
        st.write("Check the billing class, modifier and reporting date before comparing rows. "
                 "A facility charge may exclude separate professional fees. "
                 "Open the source details to see which file supplied each record.")

def active_choices(context):
    # Preserve the engine's exact order. A button submits the same number as chat.
    plans = context.get("pending_selection")
    if plans:
        return [f"{p['payer_name']} — {p['plan_name']}" for p in plans]
    pending = context.get("pending_procedure") or {}
    options = getattr(ai_engine, "_OPTIONS", {}).get(pending.get("kind"), [])
    return [f"{name} ({code})" if code and code not in name else name
            for name, code, _ in options]


choices = active_choices(ctx)
selection_label = None
for pos, message in enumerate(messages):
    # Only the current menu is actionable. Keep older replies as a transcript.
    if (choices and pos == len(messages)-1 and message["role"] == "assistant"
            and len(choices) <= 15 and not message.get("pricing_results")
            and message["content"].startswith(("Which ", "I found the following payer-plan"))):
        with st.chat_message("assistant"):
            st.markdown(message["content"].split("\n")[0])
            if (ctx.get("pending_procedure") or {}).get("kind") == "screening colonoscopy":
                st.caption("These are two screening codes in the files. Check the order if unsure. Other codes may apply.")
            for number, choice in enumerate(choices, 1):
                label = f"{number} · {choice}"
                if st.button(label, key=f"pick_{cid}_{pos}_{number}", use_container_width=True):
                    selected, selection_label = str(number), label
            st.caption("Select an option, type its number, or ask a new pricing question.")
            if st.button("Cancel selection", key=f"cancel_{cid}_{pos}"):
                selected = "cancel"
            if "elapsed" in message:
                t = message["elapsed"]
                st.caption("Under 0.01 seconds" if t < .01 else f"Response time · {t:.2f} seconds")
    else:
        render_message(message)
waiting = ctx.get("pending_selection") or ctx.get("pending_procedure")
typed = st.chat_input("Choose or cancel" if waiting else
                      "Ask about prices", key=f"prompt_{cid}")
prompt = typed or selected
if prompt and prompt.strip():
    if contains_identifier(prompt):
        st.warning(NOTICE)
        st.stop()
    if typed and not waiting and med.chat_term(typed):
        med.open_med(med.chat_term(typed))
        st.rerun()
    user_message = {"role": "user", "content": (selection_label if not typed and selection_label else prompt)}
    render_message(user_message)
    with st.spinner("Checking hospital pricing records…"):
        start = perf_counter()
        results = []
        try:
            answer = ask_ai(prompt, ctx)
            results = list(ctx.get("pricing_results", []))
        except Exception as exc:
            print("Lookup failed", type(exc).__name__)
            answer = "I couldn’t complete the lookup. Try again or start a new conversation."
        elapsed = perf_counter() - start
        chat["elapsed"] = elapsed
        log_performance(elapsed)
    messages.append(user_message)
    messages.append(dict(role="assistant", content=answer,
                            elapsed=elapsed, pricing_results=results))
    if cid is None:
        cid = ss.next_id
        ss.next_id += 1
        chat["title"] = chat_title(prompt)
        ss.active_id = cid
        ss.draft = None
    # Insertion order reflects the last submitted turn, not sidebar clicks.
    ss.chats.pop(cid, None)
    ss.chats[cid] = chat
    st.rerun()
