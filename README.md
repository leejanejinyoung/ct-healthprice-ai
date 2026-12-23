# CT HealthPrice AI

**Jane Lee · Connecticut hospital price transparency · Private research pilot v5.2.1**

A hospital can list two prices for the same procedure and leave the outpatient price blank. CT HealthPrice AI helps people find those entries, see what each one covers and recognize when the data cannot answer their question.

[Open the pilot with reviewer access](https://healthprice.leejanejinyoung.com/) · [Read the technical documentation](TECHNICAL.md)

## Try the local demo

From the repository root, use Python 3.12 in a fresh virtual environment.

```sh
python -m pip install -r requirements.txt
python -m streamlit run demo.py --server.address 127.0.0.1
```

The demo opens on a fictional plan with two pricing fields. Switch to Plan A to see how the same cash price appears beside a fixed negotiated amount. The demo calls the pilot's actual medication classifier and display functions. It needs no API key, hospital files or reviewer login.

To run the offline suite, stop the demo with Ctrl+C and run `python -m unittest discover -v`. The suite includes 44 pilot regression tests and one demo test covering five plan selections.

## A question that changed the design

> How much does laparoscopic cholecystectomy cost at Hartford Hospital?

An early search missed two published prices. The outpatient rows had no cash amount, while rows that applied to **both inpatient and outpatient care** contained prices. The pilot now asks which procedure the user means and keeps the hospital selection while they answer.

For CPT 47562, the Hartford file lists **$3,550 and $3,820**. The app shows both, explains the missing outpatient-only amounts and leaves the billing class unspecified. For CPT 47564, the same file has no published cash amount. The app explains the gap without substituting a statewide price.

## Explore the hosted pilot with a reviewer login

| Try this | What to look for |
| --- | --- |
| Ask “How much does a lumbar MRI cost?” | Choose the contrast option before seeing prices. |
| Ask “How much does a lumbar MRI without contrast cost with ConnectiCare?” | Compare the choices named Commercial and ConnectiCare Commercial in separate lookups. They return different records. |
| Open hospital medication search and enter “Advil” | Review the ingredient match, form, strength and reported quantity. Choose a plan to see its pricing method alongside self-pay. |
| Turn on Large text and switch between Simple and Detailed | Read one entry at a time or inspect the underlying records. Reopen an earlier conversation in the same tab. |

Use public pricing questions only. Leave out names, member IDs and personal health information. The site cannot determine personal costs or retail pharmacy prices.

## What the pilot covers

| Measure | Accepted release snapshot |
| --- | ---: |
| Hospital source files | 17 |
| Reported location entries | 22 |
| Files contributing eligible medication entries | 12 |
| Medication cash entries | 27,787 |
| Distinct medication plan records, including percentages and rules | 974,774 |

One file can cover several locations. Counts describe the available records, and multiple records can refer to the same procedure or medication. The pilot covers a subset of Connecticut hospitals.

## How it works

Python handles common clarifications and plan selection. For other procedure questions the OpenAI Responses API can call three Python tools that search DuckDB. Streamlit renders captured records as cards or tables. Medication searches use a separate SQLite index built from hospital data.

The distinction matters for insurance. In one source, the same entry contained 64.9% of billed charges and a dollar field of 0.65. Version 5.2.1 displays the percentage and places the ambiguous value in a collapsed source section. The interface makes no estimate of the user's share.

## Evidence and limits

The pilot passed its deployment checks and received user acceptance. A separate local run passed 44 regression tests covering conversation routing, history, facility selection and care settings. Those tests do not measure the accuracy of every hospital record or every possible question.

See [architecture, data rules and release checks](TECHNICAL.md) for the evidence behind these results. This documentation describes a hosted pilot. Reproducing it requires the prepared databases and application configuration.


## Repository scope

The six pilot modules are included for code review. SQL queries are embedded in [query_tools.py](query_tools.py) and [medication5.py](medication5.py). See [conversation.py](conversation.py) for plan selection and [ai_engine.py](ai_engine.py) for tool routing.

The dependency file targets the demo and offline tests only. The full application also uses the OpenAI Python SDK and python-dotenv, an API key, prepared DuckDB tables and a medication SQLite index. The private gateway, deployment tools, original datasets and generated databases are excluded. The technical guide describes these components for context.
