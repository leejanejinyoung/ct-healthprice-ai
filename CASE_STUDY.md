# CT HealthPrice AI

**Jane Lee · Product design and data engineering · Private Connecticut pilot v5.2.1**

## Hospitals have to publish their prices. Why don’t more patients use that information?

> “How much does a lower back MRI cost at Hartford Hospital? How about at Saint Francis?”

Section 2718(e) of the Public Health Service Act, added by the Affordable Care Act, requires hospitals to publish their standard charges and update them annually.¹ Federal rules require a machine-readable file² and a consumer-friendly way to check prices for services patients can schedule in advance.³

Patients should benefit the most from hospital price transparency. Yet private companies have built businesses around collecting and analyzing this public data.⁴ The information should be brought together and made freely accessible to patients as a public good.

I built CT HealthPrice AI so Connecticut patients and caregivers could have a conversation about hospital prices in their own words. They should be able to compare the same procedure at two hospitals without having to find, combine and clean the files themselves.

## Asking a question in plain language

A patient who needs a lower back MRI shouldn’t have to look up a CPT code to ask about the cost. I used the OpenAI API to make the search conversational. When the type of scan is unclear, the app asks a follow-up question. Patients can tap a button to answer.

> **Which lumbar MRI would you like to look up?**
>
> Without contrast · With contrast · Without and with contrast

When someone selects “Without contrast,” the app uses CPT 72148. Behind the scenes, deterministic Python functions run SQL queries against a DuckDB database of hospital records. The prices on the results screen come directly from those records. This reduces the risk of AI inventing a price and lets people check the source.

## How I transformed the data and improved the search

When I looked up laparoscopic gallbladder removal at Hartford Hospital, the outpatient rows for code 47562 had no cash price. Two prices appeared under “both,” meaning inpatient and outpatient care.

| Hartford Hospital · CPT 47562 · April 2026 | Published cash amounts |
| --- | --- |
| Outpatient only | No cash amount listed |
| Inpatient and outpatient | Two entries, $3,550 and $3,820 |

Including “both” expanded the results for this procedure from 15 entries in three files to 31 in eight. I also separated professional and facility fees so patients could see when a price covered only part of the surgery. Each entry identifies its source.

## Searching for a medication

Patients can start a medication search with just a name. I gave it a separate search screen backed by a SQLite index built from the hospital files.

For example, a search for acetaminophen returned 99 choices during testing. Patients can narrow the list to tablets and select 500 mg. I made “TAB” and “TABLET” match the same filter so patients don’t have to know how each hospital abbreviates the word. They can check the reported quantity and open the source details to see the original wording.

## Making the results easier to read

Three physicians tested the pilot. Their feedback prompted me to think about what it takes to use the app on a phone. I added a large text setting for older adults and anyone who prefers bigger type. A back to top button takes users back to that setting. The simple view shows one entry per card, while the detailed view lets physicians and hospital staff inspect the underlying records.

The private pilot runs on AWS Lightsail and covers 17 source files with 22 reported locations. The project has 45 automated tests. My next step is to ask Connecticut patients and caregivers to compare two hospitals, explain what each price covers and tell me where they got stuck. My goal is to make this available in every state.

[Open the pilot  /  Reviewer sign-in required](https://healthprice.leejanejinyoung.com/)

### Sources

¹  [Public Health Service Act § 2718(e)  ·  42 U.S.C. § 300gg-18(e)](https://www.law.cornell.edu/uscode/text/42/300gg-18#e)

²  [45 CFR § 180.50  ·  Machine-readable hospital charges](https://www.law.cornell.edu/cfr/text/45/180.50)

³  [45 CFR § 180.60  ·  Shoppable services and qualifying price estimators](https://www.law.cornell.edu/cfr/text/45/180.60)

⁴  [Turquoise Health  ·  Public rate search and commercial analytics plans](https://turquoise.health/plans/employers)
