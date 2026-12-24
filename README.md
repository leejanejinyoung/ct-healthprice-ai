# CT HealthPrice AI

**Jane Lee · Connecticut hospital price transparency · Private research pilot v5.2.1**

> How much does a lower back MRI cost at Hartford Hospital? How about at Saint Francis?

Hospitals publish their prices, but comparing two hospitals can still mean downloading separate files, sorting through billing codes and figuring out which charges cover the same service. I built CT HealthPrice AI so patients and caregivers in Connecticut could ask that question in their own words and see the records behind the answer.

[Read the case study](CASE_STUDY.md) · [Download the PDF](Jane_Lee_CT_HealthPrice_AI.pdf) · [Open the pilot](https://healthprice.leejanejinyoung.com/) (reviewer login) · [Technical guide](TECHNICAL.md)

**No login?** [Run the medication demo locally](#run-the-medication-demo-locally) with fictional records. It works without an API key or hospital files.

## Why one search returns two prices

An early search for gallbladder removal at Hartford Hospital came up empty. I checked the hospital file and found two cash prices for CPT 47562. The rows labeled *outpatient* had no amount. The hospital had listed **$3,550 and $3,820** on rows marked for *both* inpatient and outpatient care.

I changed the search to include those shared rows and keep their original setting visible. The hospital left the billing class blank, so the app shows both entries and asks the reader to confirm which applies.

![Hartford Hospital lists $3,550 and $3,820 for CPT 47562. Both entries apply to inpatient and outpatient care, with billing type unreported.](screenshots/hartford.webp)

For a related procedure, CPT 47564, Hartford published no cash amount in this file. The app explains the gap and keeps the search limited to Hartford.

## Explore the pilot

Use public pricing questions only. Leave out names, member IDs and personal health information. Published rates alone cannot tell you what you will owe.

### Compare MRI prices

Ask **“How much does a lumbar MRI cost?”** The app asks whether the scan uses contrast. Choose **without contrast** and it looks up CPT 72148. You can open each result to check the source file, reporting date and billing details.

<details>
<summary>See how the app flags a price shared across locations</summary>

The Bridgeport file also lists Milford Hospital. The $802.78 entry alone cannot confirm a Milford-specific price.

![Lumbar MRI self-pay results with a multiple-location notice for Bridgeport and Milford and a separate Greenwich Hospital card.](screenshots/lumbar-mri.webp)

</details>

### Look up an insurance plan

Ask **“How much does a lumbar MRI without contrast cost with ConnectiCare?”** The file labels *Commercial* and *ConnectiCare Commercial* lead to different records. The app lets you choose the exact plan before it displays rates.

<details>
<summary>See the ConnectiCare plan choices and a negotiated rate</summary>

Selecting **Commercial** returns a Manchester Memorial Hospital record with a $1,211.80 negotiated rate. The card shows the $2,182.32 cash price separately.

![Eight payer and plan choices followed by the Commercial result, with the negotiated rate, cash price and an unreported historical median.](screenshots/insurance.webp)

</details>

### Find a hospital medication price

Open **Search hospital medication prices** and enter **Advil**. Check the ingredient match, then narrow the list by form and strength. Compare the reported quantity and unit before choosing an entry. A plan can list a percentage or a payment rule instead of a fixed amount. These records describe hospital charges. Retail pharmacy prices can differ.

The simple view shows one procedure entry per card. The detailed view lets physicians and hospital staff inspect the underlying records. A large text setting makes results easier to read. Conversations stay in the current tab until you refresh it.

## Run the medication demo locally

From the repository root, use Python 3.12 in a fresh virtual environment.

```sh
python -m pip install -r requirements.txt
python -m streamlit run demo.py --server.address 127.0.0.1
```

The demo uses the pilot’s medication display code with five fictional plans. Start with **Plan B**, then switch to **Plan A**. The hospital cash price stays at $8.00. Plan B reports 72% of billed charges, while Plan A lists a fixed negotiated rate of $6.25.

Stop the demo with Ctrl+C and run the offline tests.

```sh
python -m unittest discover -v
```

The offline tests cover privacy checks, procedure clarification, conversation history, hospital selection, care settings and the five demo plans. They check application behavior using controlled examples. They cannot establish the accuracy of every published hospital record.

## What the pilot covers

| Connecticut pilot snapshot | Count |
| --- | ---: |
| Hospital source files | 17 |
| Reported location entries | 22 |
| Files contributing medication records | 12 |
| Medication self-pay entries | 27,787 |
| Distinct medication plan records, including percentages and rules | 974,774 |

The pilot covers a subset of Connecticut hospitals. One file may cover several locations, and one medication can appear in many plan records.

## How a question becomes a result

- **Procedures.** [Python routing](ai_engine.py) handles common clarifications and [conversation state](conversation.py) keeps track of the selected plan. For other questions, the OpenAI Responses API can call [Python functions that query DuckDB](query_tools.py). The [results interface](pricing_ui.py) displays amounts from the returned records.
- **Medications.** A [separate search](medication5.py) queries a prepared SQLite index. It keeps the hospital’s reported quantity, unit and pricing method with each entry.
- **Hosted pilot.** [The Streamlit app](app.py) runs on AWS Lightsail. The repository includes the application code for review. Running the full pilot also requires the OpenAI Python SDK, python-dotenv, an API key and prepared databases. The private login gateway, deployment tools and hospital datasets are excluded.

See the [technical guide](TECHNICAL.md) for the architecture, data cleaning decisions, pricing rules and release checks.
