"""Local CT HealthPrice AI medication preview. Launch with streamlit run."""
from pathlib import Path
from privacy import NOTICE, contains_identifier
from collections import namedtuple
import re
import duckdb
import streamlit as st
from functools import lru_cache

Row = namedtuple('Row', 'code name qty unit care fee modifier price source hospital sites date position2',defaults=[False])
def load(path):
    # Keep stored identifiers intact, including leading zeroes and punctuation.
    def clean(c):
        return f"""nullif(trim(cast("{c}" as varchar)), '')"""
    a,b=[f"upper({clean(c)})" for c in ('code|1|type','code|1| type')]
    tags=[f"(coalesce({a},{b})='NDC' and not coalesce({a}<>{b},false))"]
    tags += [f"""upper(trim("code|{i}|type"))='NDC'""" for i in (2,3,4)]
    ids=', '.join(f"case when {tag} then {clean('code|'+str(i))} end" for i,tag in enumerate(tags,1))
    with duckdb.connect(str(path),read_only=True) as db:
        db.execute("SET threads=2")
        # Retain one cash entry when the same entry repeats across payer rows.
        db.execute(f"""
        create temp table meds as
        with selected as (
          select list_distinct(list_value({ids})) as codes,
                 case when {tags[1]} then trim("code|2") end as second_id,
                 trim(description) as descr, drug_unit_of_measurement as qty,
                 upper(trim(drug_type_of_measurement)) as unit_type,
                 lower(trim(setting)) as care, billing_class, modifiers,
                 "standard_charge|discounted_cash" as cash, source
          from raw_pricing
          where lower(trim(setting)) in ('both','outpatient') and ({' or '.join(tags)})
        )
        select codes[1] as ndc, descr, qty, unit_type, care, billing_class, modifiers, cash, source, bool_and(coalesce(second_id=codes[1],false)) as pos2
        from selected where len(codes)=1 and nullif(descr,'') is not null
          and qty>0 and isfinite(qty) and nullif(unit_type,'') is not null
          and cash>0.01 and cash<1000000 and isfinite(cash) and nullif(trim(source),'') is not null group by 1,2,3,4,5,6,7,8,9
        """)
        data=db.execute("""
        select distinct m.ndc,m.descr,m.qty,m.unit_type,m.care,m.billing_class,m.modifiers,m.cash,m.source, h.hospital_name, h.hospital_location, cast(h.reporting_date as varchar),m.pos2
        from meds m left join vw_hospital_source h on m.source=h.source
        order by 2,1,3,4,10,9,5,6,7,8
        """).fetchall()
    return [Row(*x) for x in data]

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

SOURCE = "393859332_manchester-memorial-hospital_standardcharges.csv"

def standard_shape(code):
    return (bool(re.fullmatch(r'[0-9]+-[0-9]+-[0-9]+', code))
            and tuple(map(len,code.split('-'))) in {(4,4,2),(5,3,2),(5,4,1),(5,4,2)})

def comparison_key(code):
    # FDA format conversion for a coverage diagnostic only. Never changes the displayed ID.
    if standard_shape(code):
        return ''.join(s.zfill(w) for s,w in zip(code.split('-'),(5,4,2)))
    return code if re.fullmatch(r'[0-9]{11}',code) else None

def signature(description,setting,quantity,unit):
    def clean(s):
        return ' '.join(str(s or '').upper().split())
    try:
        q=Decimal(str(quantity))
        if not q.is_finite(): q=None
    except InvalidOperation:
        q=None
    return clean(description),clean(setting),q,clean(unit)

def digits(v):
    return v.partition('.')[0].lstrip('0') or '0'

def reconcile(path):
    file=path.parent/'data'/'raw'/SOURCE
    with duckdb.connect(str(path),read_only=True) as db:
        db.execute("SET threads=2")
        records=db.execute("""
          select trim("code|2"), description, setting, drug_unit_of_measurement,
                 drug_type_of_measurement, count(*)
          from raw_pricing where source=? and upper(trim("code|2|type"))='NDC'
          group by 1,2,3,4,5
        """,[SOURCE]).fetchall()
    stored=defaultdict(Counter)
    index=defaultdict(set)
    for code,desc,care,qty,unit,n in records:
        if code and re.fullmatch(r'[0-9]+(?:[.]0+)?',code):
            index[digits(code)].add(code)
            if '.' in code:
                stored[code][signature(desc,care,qty,unit)]+=n
    candidates=defaultdict(lambda:defaultdict(Counter))
    if not stored: raise ValueError("No Manchester decimal identifiers found in position 2.")
    with file.open(encoding='cp1252',newline='') as fh:
        rows=csv.reader(fh,strict=True)
        next(rows); next(rows)
        heads=[s.lower().replace(' ','') for s in next(rows)]
        fields=['code|2','code|2|type','description','setting','drug_unit_of_measurement','drug_type_of_measurement']
        if any(heads.count(k)!=1 for k in fields):
            raise ValueError("Missing or repeated Manchester CSV headers. Check row 3.")
        cols=[heads.index(k) for k in fields]
        for row in rows:
            if not row: continue
            if len(row)<=max(cols): raise ValueError(f"Incomplete CSV record near line {rows.line_num}")
            v,kind,desc,care,qty,unit=(row[j].strip() for j in cols)
            if kind.upper()=='NDC' and re.fullmatch(r'[0-9]+(?:[.]0+)?',v) and digits(v) in index:
                candidates[digits(v)][v][signature(desc,care,qty,unit)]+=1
    audit={}
    for code,counts in sorted(stored.items()):
        key=digits(code)
        options=candidates[key]
        raw=next(iter(options)) if len(options)==1 else None
        recovered=None
        if not options: status='No matching CSV digits'
        elif len(options)>1 or len(index[key])>1: status='Ambiguous identifiers'
        elif '.' in raw: status='Decimal in original file'
        elif sum(options[raw].values())!=sum(counts.values()): status='Row counts differ'
        elif options[raw]!=counts: status='Descriptions, settings or units differ'
        else:
            recovered=raw
            status='Recovered 11 digits' if comparison_key(raw) else 'Recovered text only'
        audit[code]=dict(status=status,original=recovered,stored_rows=sum(counts.values()),
                        csv_candidates={v:sum(c.values()) for v,c in options.items()})
    return audit

def evidence(r,audit):
    return audit.get(r.code,{}) if r.source==SOURCE and r.position2 else {}

def accepted(r,audit):
    original=evidence(r,audit).get('original')
    if original and comparison_key(original): return original
    if standard_shape(r.code): return r.code
    return None

def summary(rows,audit):
    shared=defaultdict(set)
    original=defaultdict(set)
    for r in rows:
        code=accepted(r,audit)
        if not code: continue
        key=(comparison_key(code),normalized(r.name),r.qty,r.unit)
        shared[key].add(r.source)
        if standard_shape(r.code): original[key].add(r.source)
    return {
        'Manchester decimal identifiers':len(audit),
        'Manchester raw rows':sum(a['stored_rows'] for a in audit.values()),
        'CSV identifiers recovered':sum(bool(a['original']) for a in audit.values()),
        'Recovered with 11 digits':sum(a['status']=='Recovered 11 digits' for a in audit.values()),
        'Recovered text requiring format review':sum(a['status']=='Recovered text only' for a in audit.values()),
        'Unresolved identifiers':sum(not a['original'] for a in audit.values()),
        'Eligible entries gaining exact search':sum(bool(evidence(r,audit).get('original') and accepted(r,audit)) for r in rows),
        'New groups spanning multiple files':sum(len(files)>1 and len(original.get(k,()))<2 for k,files in shared.items()),
        'Eligible entries still needing code review':sum(not accepted(r,audit) for r in rows)
    }

@lru_cache(maxsize=40000)
def normalized(text):
    # Group for browsing only. Keep punctuation, release, route and ingredient qualifiers.
    text=" ".join(text.upper().split())
    for label,pattern in FORMS.items():
        if label=="Tablet": pattern=r"TABLETS?|TABS?"
        text=re.sub(r"\b(?:"+pattern+r")\b",label.upper(),text)
    return re.sub(r'(?<=\d)\s*(MG|MCG|ML|G|IU|MEQ)\b',r' \1',text)

def display(text):
    text=re.sub(r'\b(MG|MCG|ML|MEQ)\b',lambda m: {'MG':'mg','MCG':'mcg','ML':'mL','MEQ':'mEq'}[m[0]],text)
    for label in FORMS:
        text=re.sub(r'\b'+label.upper()+r'\b',label.lower(),text)
    return re.sub(r'^[A-Z]{5,}\b',lambda m:m[0].capitalize(),text)

def matches(rows,query,source=None,audit=None):
    audit=audit or {}
    query=normalized(query).casefold()
    if not query: return []
    code=re.sub(r'^ndc\s*[:#]?\s*','',query)
    by_id=bool(re.fullmatch(r'[0-9. -]+',code))
    terms=re.findall(r'[a-z]+|[0-9]+(?:\.[0-9]+)?',query)
    if not terms: return []
    def hit(r):
        if source and r.source!=source: return False
        if by_id: return code==accepted(r,audit)
        words=re.findall(r'[a-z]+|[0-9]+(?:\.[0-9]+)?',normalized(r.name).casefold())
        return all(t in words for t in terms)
    return [r for r in rows if hit(r)]

def group(rows):
    groups={}
    for r in rows:
        key=normalized(r.name)
        groups.setdefault(key,[]).append(r)
    return groups

FORMS = {
    "Tablet":r"TABLETS?|TABS?|CAPLETS?",
    "Capsule":r"CAPSULES?|CAPS?",
    "Solution":r"SOLUTIONS?|SOLN",
    "Suspension":r"SUSPENSIONS?|SUSP",
    "Injection":r"INJECTIONS?|INJ",
    "Suppository":r"SUPPOSITORY|SUPPOSITORIES|SUPP",
    "Powder":r"POWDER|PWD",
    "Syrup":r"SYRUP|SYRP",
    "Cream":r"CREAM",
    "Ointment":r"OINTMENTS?|OINT",
    "Patch":r"PATCH|PATCHES",
}
def forms(description):
    return [label for label,pattern in FORMS.items()
            if re.search(r'\b(?:'+pattern+r')\b',description.upper())] or ["Other or unclear"]

def strengths(description):
    # Literal text cues only. Keep denominators and any additional ingredients visible.
    pattern=r'(?<![\d.])(?:\d+(?:\.\d+)?|\.\d+)\s*(?:MCG|MG|G|GRAMS?|UNITS?|IU|MEQ|%)' \
            r'(?![A-Z])(?:\s*/\s*(?:\d+(?:\.\d+)?\s*)?(?:ML|L|MG|G|MCG|UNITS?)\b)?'
    return [re.sub(r'\s+','',s) for s in re.findall(pattern,description.upper())] or ["Other or unclear"]

def reset_results():
    st.session_state.page_med=0
    st.session_state.pop("med_plan_choice",None)
    st.session_state.pop("med_with_rates",None)

def reset_form():
    st.session_state.pop("strength_med",None)
    reset_results()

def move_page(delta):
    st.session_state.page_med+=delta

def first_page():
    st.session_state.page_med=0

import sqlite3
from contextlib import closing
from functools import lru_cache
FILE=Path(__file__).resolve().with_name("meds5.sqlite")
@lru_cache(maxsize=2)
def read_data(stamp):
    with closing(sqlite3.connect(FILE.as_uri()+"?mode=ro",uri=True)) as db:
        rows=[Row(*row) for row in db.execute("select * from entries order by rowid")]
        audit,totals=json.loads(db.execute("select info from audit").fetchone()[0])
    return rows,audit,totals,{row:i for i,row in enumerate(rows,1)}

import math
def valid(value):
    return value is not None and math.isfinite(value) and .01<value<1000000

def kind(amount,pct,algo,method,median):
    has_pct=pct is not None
    has_rule=bool(algo)
    if valid(amount) and (has_pct or has_rule): return "Mixed"
    if has_pct and has_rule: return "Percentage + rule"
    if has_pct: return "Percentage"
    if has_rule: return "Rule"
    if valid(amount):
        return "Review" if re.search('percent|algorithm',method or '',re.I) else "Dollar"
    return "History only" if valid(median) else "Review"

def rates(chosen,ids):
    # Only load plan labels and methods here. Fetch details for the visible cards.
    result=defaultdict(lambda:defaultdict(set))
    with closing(sqlite3.connect(FILE.as_uri()+"?mode=ro",uri=True)) as db:
        for row in chosen:
            for payer,plan,style in db.execute("select distinct payer,plan,style from rates where entry=?",(ids[row],)):
                result[payer,plan][row].add(style)
    return result

def details(row_id,pair):
    with closing(sqlite3.connect(FILE.as_uri()+"?mode=ro",uri=True)) as db:
        return db.execute("""select r.style,r.amount,r.pct,r.median,n.info
          from rates r join notes n on r.note=n.id
          where r.entry=? and r.payer=? and r.plan=?
          order by r.style,r.pct,r.amount,r.median,r.note""",(row_id,*pair)).fetchall()

def show_record(data):
    style,amount,pct,median,info=data
    method,algo,generic,payer_note,footnote=json.loads(info)
    st.write("**"+("Multiple fields reported" if style=="Mixed" else style)+"**")
    if style=="Mixed":
        st.info("The hospital filled in multiple pricing fields. We cannot confirm a fixed dollar rate for this entry.")
    if pct is not None:
        if math.isfinite(pct) and pct>1:
            st.metric("Reported percentage",str(pct).removesuffix(".0")+"%")
        else:
            st.write("Percentage field as stored · "+str(pct)+" (scale or value needs review)")
        st.write("This percentage is part of the hospital’s pricing method. It does not tell you your share. We do not apply it to the cash price.")
    if amount is not None:
        if valid(amount) and style=="Dollar":
            st.metric("Negotiated dollar rate",f"${amount:,.2f}")
        elif valid(amount):
            with st.expander("Original dollar field for review"):
                st.text("Source value · "+str(amount))
                st.write("This value may repeat a percentage in decimal form. Do not use it as a price.")
        else:
            st.caption("Dollar field withheld for review.")
    if method:
        st.text("Method · "+method)
    if algo:
        st.text("Hospital rule · "+algo)
        if algo.upper() in {"OTHER","NA","N/A","NONE","NOT AVAILABLE"}:
            st.caption("The rule field does not provide a calculation.")
    if style=="History only":
        st.write("No usable current negotiated rate in this record.")
    if valid(median):
        st.metric("Historical median allowed amount",f"${median:,.2f}")
        st.caption("Historical figure only. It does not establish the current rate.")
    if generic or payer_note or footnote:
        with st.expander("Hospital pricing notes"):
            for label,value in zip(("General","Plan","Footnote"),(generic,payer_note,footnote)):
                if value: st.text(label+" · "+value)

def plan_labels(plans):
    labels=["All cash prices"]
    for i,pair in enumerate(sorted(plans),1):
        kinds=set().union(*plans[pair].values())
        labels.append(f"{i}. {pair[0]} — {pair[1]} · "+", ".join(sorted(kinds)))
    return labels

BRANDS={"tylenol":"acetaminophen","advil":"ibuprofen"}
def search(rows,name,src,audit):
    # Only a bare brand or a brand with a simple mg strength and optional tablet form expands.
    brand=re.fullmatch(r"(tylenol|advil)(?:\s+[0-9]+\s*mg)?(?:\s+tab(?:let)?s?)?",name.strip(),re.I)
    if not brand: return matches(rows,name,src,audit),None
    ingredient=BRANDS[brand[1].lower()]
    alt=ingredient+name.strip()[len(brand[1]):]
    hits=set(matches(rows,name,src,audit))|set(matches(rows,alt,src,audit))
    return [r for r in rows if r in hits],ingredient

def chat_term(text):
    m=re.fullmatch(r"(?:(?:how much (?:does|is)|(?:show |find )?(?:hospital |cash |self-pay )?prices? (?:for|of))\s+)?((?:tylenol|advil|acetaminophen|ibuprofen|insulin(?: glargine)?|ceftriaxone|infliximab|pembrolizumab)(?:\s+[0-9]+\s*mg)?(?:\s+tab(?:let)?s?)?)(?: cost)?[?!.]*",text.strip(),re.I)
    return m[1] if m else None

def open_med(term=None):
    st.session_state.med_view=True
    st.session_state.pop('med_query',None)
    st.session_state.pop('form_med',None)
    st.session_state.pop('med_source',None)
    st.session_state.pop('request_med',None)
    if term:
        st.session_state.med_query=term
        st.session_state.request_med=(term,None)
    reset_form()

def close_med():
    st.session_state.med_view=False

def main():

    st.markdown("""
<style>
#med-start{scroll-margin-top:5rem}
a.med-up:link,a.med-up:visited{
 position:fixed;bottom:calc(12px + env(safe-area-inset-bottom,0px));right:12px;
 z-index:990;display:flex;align-items:center;min-height:48px;padding:0 16px;
 border:2px solid white;background:#00675f;color:white;text-decoration:none;
 font-weight:650;border-radius:28px;box-shadow:0 2px 9px #122b3340}
a.med-up:hover{background:#004e49}
a.med-up:focus-visible{outline:4px solid #d58400;outline-offset:2px}
.block-container{padding-bottom:calc(7rem + env(safe-area-inset-bottom,0px))}
</style>
<div id="med-start" tabindex="-1"></div>
<a class="med-up" href="#med-start" target="_self" aria-label="Back to top, Large text control">↑ Back to top</a>
""",unsafe_allow_html=True)
    large=st.toggle("Large text")
    st.markdown("<style>html{font-size:"+("21px" if large else "17px")+"} .stButton button{min-height:48px} [data-testid=stMarkdownContainer] p{overflow-wrap:anywhere;color:inherit}</style>",unsafe_allow_html=True)
    st.button("Back to procedure chat",on_click=close_med,use_container_width=True)
    st.title("Hospital medication prices")
    st.write("Search outpatient self-pay entries and available insurance rates, including those marked for both settings. These are hospital amounts. Retail prescription prices and personal costs can differ.")
    st.write("Leave out personal details. Enter only a medication name or a printed code.")
    rows,audit,totals,ids=read_data(FILE.stat().st_mtime_ns)
    sources={r.source:r.hospital or r.source for r in rows}
    st.write(f"{len(rows):,} eligible cash entries from {len(sources)} source files")
    with st.expander("NDC quality report",expanded=False):
        st.write("Manchester Memorial Hospital · Code column 2 · All settings")
        for label,value in totals.items():
            st.write(f"{label} · **{value:,}**")
        st.write("The last three counts use eligible outpatient and shared entries. Cross-file candidates share a billing-format code, normalized description, quantity and unit. Product identity and price equivalence remain unverified.")
        st.write("Only source-confirmed 11-digit recoveries enable new exact searches. Shorter values retain the original digits for review.")
        if audit:
            st.download_button("Save NDC quality report",json.dumps(dict(source=SOURCE,position=2,summary=totals,identifiers=audit),indent=2),"ndc_quality.json","application/json")
    with st.expander("What is included?"):
        st.write("Each entry needs one distinct nonblank NDC, a description, a positive quantity, a unit, a source and a finite cash amount above $0.01 and below $1 million. Repeated cash entries across plans appear once. A code tag alone does not verify a product.")
        st.write("Name searches match whole words in hospital descriptions. Tylenol and Advil also search ingredient names. Check every ingredient and form. Insurance details require an eligible cash listing and a named plan. Percentages and rules are shown as published. We do not calculate a dollar rate from them. Historical figures are separate. Dollar amounts at or below one cent or at or above one million are withheld. Exact searches accept supported segmented codes as printed or a recovered 11-digit code. Enter all leading zeros. Other identifiers appear only in name searches, with a review label on each record. Similar names are grouped for browsing only.")
    if not rows:
        st.warning("No eligible entries found.")
        return
    rejected = st.session_state.pop("med_rejected", False)
    if rejected:
        st.session_state.pop("med_query", None)
        st.warning(NOTICE)
    with st.form("lookup"):
        name=st.text_input("Medication name or exact NDC",placeholder="Try Tylenol, Advil or insulin glargine",max_chars=100,key="med_query")
        opts=[None]+sorted(sources,key=lambda x:(sources[x],x))
        labels=["All source files"]+[sources[k]+" · "+k for k in opts[1:]]
        src=opts[labels.index(st.selectbox("Hospital source file",labels,key="med_source"))]
        if st.form_submit_button("Find prices",use_container_width=True) and not rejected:
            # Exact printed NDCs stay in the local medication search.
            code = re.sub(r"^ndc\s*[:#]?\s*", "", name.strip(), flags=re.I)
            if not comparison_key(code) and contains_identifier(name):
                st.session_state.pop("request_med", None)
                st.session_state.med_rejected = True
                st.rerun()
            st.session_state.request_med=(name,src)
            st.session_state.pop("form_med",None)
            reset_form()
    if 'request_med' not in st.session_state: return
    name,src=st.session_state.request_med
    if not name.strip():
        st.warning("Enter a name or code.")
        return
    hits,ingredient=search(rows,name,src,audit)
    if ingredient:
        st.info(f"Also showing descriptions containing {ingredient}. These may include other ingredients or brands. Check the complete description.")
    groups=group(hits)
    st.text("Results for "+name+" · "+(sources[src] if src else "All source files"))
    if not groups:
        st.info("No eligible match in the selected files. Try a shorter name or check the printed code. Missing results do not mean the medicine is free or unavailable.")
        return
    st.subheader(f"{len(groups):,} matching descriptions" if len(groups)>1 else "1 matching description")
    st.write("Narrow the list using words and amounts in the hospital descriptions. A match may include other ingredients. Check the full name, strength and form.")
    keys=list(groups)
    choices=sorted({v for k in keys for v in forms(k)})
    form=st.selectbox("Form mentioned",["All forms"]+choices,key="form_med",on_change=reset_form)
    if form!="All forms":
        keys=[k for k in keys if form in forms(k)]
    amounts=sorted({v for k in keys for v in strengths(k)},key=lambda v: (float(re.match(r'[\d.]+',v)[0]) if v[0] in '0123456789.' else float('inf'),v))
    strength=st.selectbox("Strength or amount mentioned",["All amounts"]+amounts,key="strength_med",on_change=reset_results)
    if strength!="All amounts":
        keys=[k for k in keys if strength in strengths(k)]
    filtered=[r for k in keys for r in groups[k]]
    st.session_state.setdefault("page_med",0)
    plans=rates(filtered,ids)
    covered={row for plan in plans.values() for row in plan}
    pairs=sorted(plans)
    if pairs:
        dollars=sum(any("Dollar" in p.get(r,()) for p in plans.values()) for r in filtered)
        st.write(f"Entries with a standalone dollar rate · {dollars}")
        st.caption("Choose a plan below to see its reported dollar amounts, percentages, rules or history. Plan details cannot predict your bill.")
    selected=None
    if pairs:
        st.write(f"{len(covered)} of {len(filtered)} cash entries also have insurance information for at least one plan.")
        labels=plan_labels(plans)
        pick=st.selectbox("Compare with an insurance plan (optional)",labels,
                          key="med_plan_choice",on_change=first_page)
        idx=labels.index(pick)
        if idx:
            selected=pairs[idx-1]
            filtered=[r for r in filtered if r in plans[selected]]
            st.write("Showing only entries with information for this plan. Choose All cash prices to see every entry.")
            st.write("The negotiated rate does not tell you what you personally owe.")
        else:
            st.checkbox("Only show entries with insurance information",key="med_with_rates",on_change=first_page)
            if st.session_state.med_with_rates:
                filtered=[r for r in filtered if r in covered]
    else:
        st.info("No published plan details in this index for these results. Cash prices are below. Check with your insurer about coverage.")
    page=max(0,min(st.session_state.page_med,(len(filtered)-1)//5))
    st.session_state.page_med=page
    start=page*5
    st.subheader(f"Prices {start+1}–{min(start+5,len(filtered))} of {len(filtered)}")
    st.write("Check the ingredients and billing quantity on each entry. Do not add or multiply amounts to estimate a bill.")
    last=None
    for r in filtered[start:start+5]:
        title=normalized(r.name)
        if title!=last:
            st.subheader(display(title))
            last=title
        with st.container(border=True):
            st.write("**"+(r.hospital or "Hospital name unavailable")+"**")
            st.write(f"Reported quantity · {r.qty} {r.unit}")
            st.metric("Hospital self-pay price",f"${r.price:,.2f}")
            if selected:
                st.write("Plan · "+" — ".join(selected))
                records=details(ids[r],selected)
                for i,record in enumerate(records,1):
                    if len(records)>1: st.write(f"Plan record {i} of {len(records)}")
                    show_record(record)
            else:
                methods={k for plan in plans.values() for k in plan.get(r,())}
                if methods: st.write("Available details · "+", ".join(sorted(methods)))
                n=sum(r in plan for plan in plans.values())
                st.write((f"Insurance information · {n} plan"+("s" if n!=1 else "")) if n else "No eligible plan details listed for this entry.")
            item=evidence(r,audit)
            if not accepted(r,audit):
                st.warning("Code needs review. This amount is specific to the source file.")
            else:
                st.write("Reported code · "+accepted(r,audit))
            st.write("Locations · "+((r.sites or "Not supplied").replace("|"," / "))+" · Confirm the price at your site.")
            st.write("Inpatient and outpatient" if r.care=="both" else "Outpatient")
            with st.expander("Original record and source"):
                st.write("Original description · "+r.name)
                st.write("Stored identifier · "+r.code)
                if item:
                    st.write("Source check · "+item["status"])
                    if item["original"]: st.write("Original CSV digits · "+item["original"])
                st.write(f"Billing class · {r.fee or 'Not reported'}  /  Modifier · {r.modifier or 'Not reported'}")
                st.write("Source file · "+r.source)
                st.write(r.date or "Date unavailable")
    if len(filtered)>5:
        st.button("Previous 5",disabled=page==0,on_click=move_page,args=(-1,),use_container_width=True)
        st.button("Next 5",disabled=start+5>=len(filtered),on_click=move_page,args=(1,),use_container_width=True)
if __name__=='__main__':
    st.set_page_config(page_title="Medication preview")
    if st.session_state.get("med_view",True): main()
    else: st.button("Hospital medication prices",on_click=open_med)

