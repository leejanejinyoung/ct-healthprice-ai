# CT HealthPrice AI | Technical documentation

**Jane Lee · v5.2.1 · December 2026 · Accepted research pilot**

[Project overview](README.md) · [Architecture](#architecture) · [Data rules](#data-rules) · [Verification](#verification) · [Operations](#operations)

## Architecture

The application has two search paths. Procedure chat supports follow-up questions and tool calls. Medication search uses a structured form and an index built before deployment. Both preserve hospital source information.

```mermaid
flowchart TD
  B[Reviewer browser] --> N[NGINX on AWS Lightsail]
  N --> G[Sign-in gateway]
  G --> S[Streamlit]
  S --> P[Procedure router]
  S --> M[Medication search]
  P --> C[Python clarification and plan selection]
  P <--> A[OpenAI Responses API]
  A -->|Tool request| T[Python query tools]
  T --> D[(DuckDB)]
  C --> D
  M --> I[(SQLite medication index)]
```

Arrows show request paths. Python executes the database queries. The model receives tool descriptions and can request a function call. Database access stays in the application.

### Procedure chat

1. **Route the turn.** The application maintains messages, resolved context and pending selections for each conversation. Python handles recognized facility requests, limitations, cancellations and common procedure menus. A new pricing question can interrupt a pending choice.
2. **Identify the procedure.** If the model is needed, the reviewed code calls the Responses API with `gpt-5.4-mini`, the current question, instructions and relevant context. The loop permits up to ten iterations and disables parallel tool calls.
3. **Retrieve evidence.** The exposed functions are `search_procedure`, `compare_cash_prices` and `search_insurance_plans`. The procedure search returns at most 50 candidates. Cash and plan lookups use code type, code and care setting. A mismatch with a selected code stops that lookup.
4. **Resolve insurance in Python.** The app presents distinct named payer and plan pairs. A number or unique normalized plan name selects an option. Python calls `compare_negotiated_rates` directly with the stored pair and procedure. The model cannot call that function directly.
5. **Render the answer.** When structured results exist, the UI renders those records. Other turns can show a clarification, limitation or model-generated text. Users can inspect the setting, billing class, modifiers, source and reporting date where available.

### Implementation map

| Component | Responsibility |
| --- | --- |
| `app.py` | Streamlit navigation, per-tab conversations, display preferences, timing and medication handoff |
| `ai_engine.py` | Procedure routing, facility restrictions, tool definitions and API calls |
| `conversation.py` | Plan choices, selection validation and captured pricing results |
| `query_tools.py` | Read-only DuckDB queries, negotiated method classification and summaries |
| `pricing_ui.py` | Procedure cards, billing-class summaries, tables and charts |
| `medication5.py` | Medication eligibility, source reconciliation, search and plan display |
| v5.2 `release.py` | Local medication index build, snapshot checks and optional deployment |
| `gateway.py` | Reviewer sessions, sign-out and authenticated HTTP and WebSocket traffic |

## Data rules

### Source files and settings

The original ingestion used pandas to read hospital CSV files with the third row as the header, retained each filename in `source` and loaded the combined data into DuckDB as `raw_pricing`. The pilot used cp1252 to handle encoding issues. A refresh should check headers and encoding for each new file.

Procedure queries use `procedure_search_fast` and `procedure_pricing_fast`. A source join to `vw_hospital_source` supplies hospital metadata. A hospital file and a physical site are different units of analysis. For instance, a shared Bridgeport and Milford listing alone cannot establish a Milford-only price.

Statewide searches default to outpatient plus rows marked both. Explicit inpatient searches include inpatient plus both. A shared row keeps its original label. The query counts distinct sources across the complete result because a single file can contribute both kinds of rows.

| CPT | Outpatient-only entries / files | Expanded entries / files |
| --- | ---: | ---: |
| 72148 | 11 / 8 | 15 / 11 |
| 77067 | 19 / 12 | 27 / 15 |
| 47562 | 15 / 3 | 31 / 8 |

For CPT 47562, three outpatient files and seven shared-setting files overlap by two. That yields eight distinct files. The overall range includes different billing components. The detailed display groups standard-flagged entries by billing class and leaves missing classes separate. Adding these figures would not establish a bill.

### Medication catalog

The v5.2 builder reads DuckDB and reconciles selected Manchester identifiers against the original hospital CSV. It creates a SQLite index with cash entries, plan records, source notes and audit metadata. Version 5.2.1 changed the display and reused that index.

- Inspect four code positions for a National Drug Code (NDC). Require one distinct candidate, a description, source, positive finite quantity, nonblank unit and an outpatient or shared setting.
- Require a finite cash amount greater than $0.01 and below $1,000,000. These are pilot filters. An excluded amount does not establish a free service.
- Collapse repeated payer rows using the stored code, description, quantity, unit, setting, billing class, modifiers, cash amount and source. Link named plans to that same combination. This approach omits plan-only entries without eligible cash records.
- Expand supported Advil and Tylenol searches to include ibuprofen and acetaminophen. Normalize common wording such as TAB and TABLET for browsing. Keep the source description, identifier and quantity available. Ingredient matches can include different products.
- Keep shorter recovered identifiers for review without guessing missing digits. The Manchester audit recovered original text for 1,536 identifiers. Of these, 899 contained 11 digits and 637 required format review. The 916 entries gaining exact search count eligible records, so that figure need not equal the identifier count.

### Interpreting plan records

| Reporting category | Distinct indexed records | Display rule |
| --- | ---: | --- |
| Dollar | 166,614 | Show the standalone negotiated amount. |
| Mixed | 515,110 | Explain that multiple fields are present. Keep the dollar value collapsed for source review. |
| Percentage | 152,090 | Show the reported percentage. Flag uncertain scale or value for review. |
| Percentage and rule | 315 | Preserve both pieces of information. |
| Rule | 140,645 | Show the hospital text, including a warning for recognized placeholders. |
| **Total** | **974,774** | **Includes records without a fixed dollar price.** |

The app presents available historical median allowed amounts separately. It does not apply percentages to cash prices or turn a hospital rule into an estimated personal cost.

The Advil audit illustrates why. One Saint Francis entry for ibuprofen oral suspension showed 64.9% of billed charges and a dollar field of 0.65. That value resembles a rounded decimal representation of the percentage. The source excerpt does not establish why the values coincide. The pilot preserves the original field for inspection.

The earlier dollar-only index found 9 payer-plan pairs for one of 118 cash entries. The expanded index found plan information across all 118 entries and 162 distinct payer-plan pairs in aggregate. The audit identified 1,588 raw mixed rows across 24 entries. These counts describe different levels of the data. They do not imply 162 plans for each entry.

## Verification

| Evidence | Result | Scope |
| --- | --- | --- |
| Local regression rerun | 44 of 44 passed | 19 clarification, 6 history, 11 hospital and 8 setting tests using controlled data or mocked dependencies |
| Earlier interactive evaluation | 20 of 20 passed on rerun | Included personal-cost limitations and a shared-location request. Used an earlier data scope. |
| Expanded settings evaluation | 10 of 10 passed | Included distinct commercial plans, shared settings and missing Hartford prices |
| v5.2 medication build | 27,787 cash entries from 12 files | Checked the Manchester recovery, Advil coverage and Tylenol benchmark against the local snapshot |
| v5.2.1 AWS release | Passed | Staged procedure counts, medication search, mixed and percentage plan selections, chat navigation, Streamlit health and signed-out HTTPS |
| Pilot acceptance | User reported acceptance | Qualitative sign-off. No formal accessibility certification or population-level accuracy study. |

Keep these results separate. The test groups overlap and reflect different versions. The staged plan-selection checks establish that the screen loaded and cash remained visible. Inspect the mixed-field presentation separately.

### Repeatable reviewer checks

1. Ask for a lumbar MRI without specifying contrast. Select without contrast and confirm CPT 72148, 15 cash entries and 11 source files.
2. Request ConnectiCare for that code. Confirm eight choices. Commercial returns one outpatient entry. ConnectiCare Commercial returns three shared-setting entries from three files.
3. Ask for gallbladder surgery using “laparoscopic cholecystectomy at Hartford Hospital.” Pick CPT 47562. Confirm both amounts and the explanation of missing outpatient-only prices. Ask for CPT 47564 at Hartford and check that no statewide substitute appears.
4. Search Advil. Select a mixed plan for the Saint Francis oral suspension if available. Confirm that the self-pay price stays visible and the ambiguous dollar field starts collapsed. Switch back to all cash prices.
5. Turn on Large text, switch conversations and return to procedure chat. Sign out, then verify that reopening the page requires authentication.

## Operations

**Access and privacy.** NGINX terminates HTTPS and routes requests through a separate login service. The reviewed gateway uses in-memory sessions with an eight-hour lifetime and supports sign-out. Streamlit history belongs to the current tab and can disappear on refresh or restart. The performance CSV records UTC timestamps and elapsed time. Model-assisted requests can transmit the question, selected context and tool outputs to the API. Do not enter patient information. These controls alone do not establish regulatory compliance or zero retention.

**Source update after v5.2.1.** The app checks for common identifiers before adding messages to history or calling the model. The medication form checks before searching and accepts exact NDC formats locally. A blocked message leaves the current selection intact. These checks can miss names and unusual identifiers or reject a legitimate query. They run on the Streamlit server after submission. Keep patient details out of all fields. Model calls request store=False, which does not guarantee zero retention. Deployment of these changes requires privacy.py alongside app.py, medication5.py and ai_engine.py.

**Release and rollback.** Build the medication index locally when data changes. Review the source audit and updated benchmarks before uploading. The installer verifies checksums, checks the expected previous release, stages tests and backs up the files it replaces. Restarting Streamlit clears open chats. Retain the release-specific rollback command privately and check sign-in, search and sign-out after a change. The 5.2.1 rollback restores the previous display module only.

**Refresh and publication.** Update the sidebar snapshot counts as well as the databases. Review any changed expectations against original hospital files. Keep credentials, SSH keys, login files, local logs, raw datasets, generated databases and deployment scripts containing host details out of a public repository. Document the database construction steps before claiming that a fresh checkout can reproduce the pilot.
