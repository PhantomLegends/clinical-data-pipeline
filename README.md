# Clinical research pipeline

**66 distinct patients** had HbA1c above 5.7% on a day after first metformin use, were at least 18 on the first day and had a recorded diabetes diagnosis. All records are synthetic.

## Dumroo Hackathon 2026 | Problem 3

Run from the extracted project directory with Python 3.13. The pipeline, demo and tests use the standard library and work offline without credentials. Supply the folder containing patients.csv, conditions.csv, medications.csv and observations.csv directly. The folder may be outside this project.

~~~powershell
python pipeline.py --data-dir "C:\path to\your four CSVs"
~~~

This single command rebuilds the store and prints the study result. Omit the option to use the default coherent-clinical-data-csv folder. Rebuilds replace the current local dataset. Study figures below describe the original challenge export only.

* Run `python demo.py` for a short live demonstration of the study, six injected faults and a small-group query. The temporary fixture is isolated from the study database.
* Run `python verify.py --data-dir "C:\path to\your four CSVs"` for an independent comparison against the matching unmodified input. The reference check assumes well-formed source values. Run `python -m unittest -v` for the adversarial fixtures and API checks.
* See [Design and AI log](Design-and-AI-log.pdf) for the one-page submission note. [Quality report](quality.json) contains aggregate audit metrics. The private audit table retains the row references.
* The source is MITRE's [Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project derives clinical vocabulary, standardized units and aggregate results from the challenge extract. No patient files are distributed.

## Ask a question in the browser

Run `python main.py` from the project directory. Leave the console open while using the app. If a browser does not open, copy the local address printed in the console. The first launch builds the database if needed. Close the console to stop the app.

Type a question and press Enter. Try "How many patients with hypertension have been prescribed lisinopril?" or "How many patients aged 65 or older when first prescribed metformin subsequently had HbA1c above 7%?" Use the term finder to insert exact vocabulary. Counts below ten stay hidden. No remote AI service receives questions.

The local parser handles common English patterns. Review the criteria shown with each answer. Use one kind of connector (`and` or `or`), one time comparison and one optional age range. Age applies to the first event in a timed question or the matching event in a single-filter question. Before and after refer to the first occurrence of the following event. For example, "HbA1c above 7% after metformin" uses the first metformin prescription. Avoid negation, complex time windows, and mixed logic. Unsupported wording may be refused or misinterpreted. The structured API remains available for more precise control.

## Spoken answers

Set ELEVENLABS_API_KEY in a local .env file beside main.py. Optional ELEVENLABS_VOICE_ID selects a preferred voice. Enable Text to Speech and Voices Read for the dropdown. Restart after changing credentials. Never share the .env file. The app loads up to 100 voices and uses the first available voice unless a preference is saved.

Audio starts automatically for released counts. Mute disables speech generation. Play answer handles browsers that block autoplay. Replay uses in-memory audio. Changing voices can spend additional credits. The browser sends the question to the local server, which validates and counts again. By default the browser requests full narration. ElevenLabs receives the aggregate finding, calculation rules and interpretation along with the voice, model and authentication. Uncheck **Read the full explanation aloud** for a short count-only response. The raw question stays local. Suppressed results have no audio. Text queries work without the speech service. Voice and mute settings persist in the browser for the local port.

## Reproduce the result

Use Python 3.13 with its standard library. Put the four original CSVs in coherent-clinical-data-csv beside pipeline.py. Run these commands from this directory in PowerShell.

~~~powershell
python pipeline.py
python api.py
python verify.py
python -m unittest -v
~~~

The build streams CSVs into a fresh SQLite file, checks relationships and replaces the prior database after success. It writes quality.json and stores the same metrics in SQLite. Allow disk space for both old and new databases during rebuilds. A missing required column, duplicate header, broken CSV quoting or decoding failure stops the build. These file failures cannot reliably be assigned to individual records. Correct the source and rebuild. The fixtures run in separate directories.

## Research definition

The supplied file has one metformin product (860975). research.sql first takes MIN(day) over all its starts per patient. It checks adulthood on that first day, so a later adult prescription cannot override an earlier start as a minor. Age uses completed years by month and day, with March 1 as the anniversary of February 29 in non-leap years. Any occurrence of SNOMED 44054006 qualifies, including a diagnosis recorded later. The observation must be 4548-4 in %, strictly above 5.7 and strictly later by calendar day. No timezone conversion is applied. EXISTS prevents repeated tests or diagnoses from multiplying counts.

There were 382 patients with the diagnosis and 215 with metformin. All 215 met the diagnosis and age conditions. Of these, 66 qualified. This is a record count of distinct people, with no inference about medication effectiveness. verify.py independently searches drug descriptions in the original files, uses unshifted date strings and decimal comparisons, and checks the result against the API. It also checks database integrity, row totals, foreign keys and unit consistency.

## Ingestion and quality

| Source | Input | Accepted | Removed |
|---|---:|---:|---:|
| Patients | 3,539 | 3,539 | 0 |
| Conditions | 35,874 | 35,874 | 0 |
| Medications | 371,210 | 371,140 | 70 |
| Observations | 1,480,409 | 1,464,520 | 15,889 |
| Total | 1,891,032 | 1,875,073 | 15,959 |

The private audit table has one source name, 1-based data record number excluding the header, and reason per removed row. It contains no raw payload. The first failing rule determines the reason. Only the data steward should use record numbers for reconciliation. quality.json gives counts by file for each affected rule. Absent rules affected zero rows. Counts overlap, for example a row may be both pseudonymized and date-shifted.

* Trim field edges. Check width and deduplicate on the complete trimmed source row within each file before projection. A SHA-256 digest is held in memory. This removed 1,249 observations. Different timestamps on one day remain distinct. Keep the first valid patient row per ID. Reject conflicting repeats and missing or unknown patient links. No orphan rows were found.
* Project only research fields. Keep patient tokens, linked event tokens where available, shifted event dates, clinical codes, generic medication names, completed ages at each event and normalized observations. Ignore unrelated fields such as billing amounts, medication reasons and demographics. Required patient birth dates and event dates must parse. Blank stops mean open-ended (22,007 conditions and 11,819 medications). Reject reversed intervals (70 medications, none metformin). Missing encounter tokens remain SQL NULL (69,531 observation input rows). See quality.json for blanks including discarded fields.
* Convert timestamps to calendar days as written for 371,140 prescriptions and 1,464,520 observations. Shift all 3,539 patient birth dates and 1,539 recorded death dates by the same patient-specific offset used for their events. Keep the other 2,000 death dates null. Store all dates as YYYY-MM-DD with a common secret day offset per patient. This preserves day differences and ordering within each patient. Compute age before shifting. Absolute dates and between-patient calendar comparisons are unavailable.
* drugs.csv maps the 161 supplied product codes to generic ingredients, joining combinations with +. Every accepted medication was mapped. Drug queries match an individual ingredient even in combinations. diagnoses.txt and units.csv define the supported clinical vocabulary. These local dictionaries were prepared for this export. Review and extend them before using new coding systems or products, particularly metformin combinations. The dictionaries have not been independently clinically validated.
* Require a known test, matching type and nonblank result. Numeric results must be finite. Use the unit for that code in units.csv. Divide globulin 10834-0 in g/L by ten for g/dL (12,773 rows). Standardize [iU]/L to U/L for 1742-6, 1920-8 and 6768-6 (30 rows). Reject 14,640 results for 33914-3 in mL/min because the required body surface area adjustment cannot be inferred from the unit. Reject other incompatible units. Source labels are taken as supplied. No physiological range imputation is applied.
* 1,356,212 accepted results were numeric. Tokenize 108,308 categorical results by test and value to avoid retaining free text. Blank and literal null categorical units are SQL NULL. The API supports numeric lab comparisons only.

## Count API

Run python api.py serve on the trusted host. It listens on loopback port 8765. In a second PowerShell window run the following examples.

~~~powershell
function Invoke-ClinicalCount($Query) {
    Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8765/count' -ContentType 'application/json' -Body ($Query | ConvertTo-Json)
}
Invoke-ClinicalCount @{diagnosis='44054006'}
Invoke-ClinicalCount @{drug='metformin'}
Invoke-ClinicalCount @{lab='4548-4'; op='gt'; value=5.7; unit='%'}
Invoke-ClinicalCount @{research=$true}
~~~

Expected counts in order are 382, 215, 1400 and 66. The standalone lab query has no age, drug or time constraint. These four shortcuts remain available. The research shortcut passes the same criteria as the first example in examples.json through the same general filter compiler as any other query. Lab operators are gt, ge, eq, le and lt. A successful response is a JSON object with one count. HTTP 403 suppresses 0 through 9 identically. HTTP 400 rejects unsupported filters, units or operators. HTTP 503 indicates unavailable storage. Parameters are bound and comparison operators come from a fixed list. The API has no row retrieval or arbitrary SQL endpoint. The same queries can be piped as JSON to python api.py query.

## Custom questions in JSON

GET /catalog.json lists the supported diagnosis codes and labels, generic ingredients, lab codes with units and categorical observation names. The catalog describes this export and contains no individual records. Choose any supported criteria. No edits to Python or SQL are required.

For example, count people aged 18 or older at their first ibuprofen start who later had a systolic blood pressure over 130 mm[Hg].

~~~json
{
  "first": {"drug": "ibuprofen", "min_age": 18},
  "all": [
    {"lab": "8480-6", "op": "gt", "value": 130, "unit": "mm[Hg]", "when": "after"}
  ]
}
~~~

Send one JSON object per POST /count. Alternatively save an object as question.json and run Get-Content -Raw question.json | python api.py query in PowerShell. To use the supplied examples directly run

~~~powershell
$questions = Get-Content -Raw examples.json | ConvertFrom-Json
$questions[3] | ConvertTo-Json -Depth 8 | python api.py query
~~~

* Use all to require every filter or any to accept one or more. Supply up to ten filters. Each can match a different event for the same patient. Use one group per request.
* Each filter selects one diagnosis code, drug ingredient, numeric lab comparison or observation code. For example {"observation":"72166-2"} asks whether smoking status was recorded. Categorical values are tokenized, so filtering by their contents is unavailable.
* Optional min_age and max_age are inclusive whole years from 0 to 130 at the event. Optional first selects the earliest matching event per patient before testing its age. For labs the value comparison defines the matching events.
* With first, use when on individual group filters to require before, after or same relative to that day. Omitting when accepts any day. The first event is always required, including with any. Absolute dates are unavailable.
* Every count uses distinct patients and the same suppression rule. Counts for the five examples on this export were 66 for the original study, 748 for hypertension plus lisinopril, 19 for either asthma code, 558 for the ibuprofen question above and 3,420 with recorded smoking status.

## Privacy and release limits

All 3,539 patient records are represented by stable, domain-separated HMAC-SHA256 tokens truncated to 128 bits. The patient token replaces the identifying fields as a group. Names, addresses, original identifiers, payer details, unshifted birth and death dates and raw free text are excluded. Encounter IDs have a separate token domain. Clinical vocabulary codes identify concepts and remain queryable. Protect private/secret.key, back it up separately and reuse it for stable linkage. Losing it prevents stable rebuilds.

The store is pseudonymized and still sensitive. The local demonstration relies on host access controls. It does not configure accounts, encryption at rest or authentication. Keep raw CSVs, private/ including audit and key, and code execution rights on a restricted steward host. Give researchers access only through an authenticated front end to the count service. Never distribute the SQLite file or key. The HTTP server is for local testing.

A threshold alone allows differencing. For example, two permitted nested lab thresholds could yield 41 and 40 and reveal a single person's membership. Before wider release, restrict queries to reviewed cohorts and coarse fixed thresholds. Maintain a shared release history across users and dataset versions. Compare proposed patient sets with past releases and partitions formed by combinations of them. Suppress complementary counts and any answer that would isolate a group smaller than ten. Audit coordinated activity and rate-limit requests. For exploratory access at scale, use a reviewed differential privacy mechanism with a shared privacy budget and consistent answers to repeated queries. These cross-query controls are design recommendations only.

## Deliberate failures demonstrated by test_pipeline.py

| Injected case | Observed response |
|---|---|
| HbA1c in mg/dL | wrong_unit |
| February 30 | invalid_date |
| Unregistered patient | unknown_patient |
| Empty result or NaN | missing_value or invalid_number |
| Copied observation | exact_duplicate |
| Individual patient filter | HTTP 400, invalid query |
| SQL-like diagnosis input | HTTP 403, suppressed |
| Nine qualifying patients | suppressed |
| Ten qualifying patients | count of 10 |
| Missing required headers | build fails and prior database remains usable |

The six rejected rows in the fixture each have a distinct audit entry. Tests also cover a later diagnosis, out-of-order prescriptions, the exact 18th birthday, same-day tests, an offset timestamp, equality at 5.7, stable tokens and unit conversion.


## Interpreting results

The /ask endpoint returns a plain-language finding, calculation rules and interpretive limits. For a before or after comparison the denominator includes everyone meeting the first-event and untimed criteria. It does not require an observation in the requested period. Other questions use the full patient population as the denominator. Percentages are rounded to one decimal place. If the comparison group would reveal a remainder smaller than ten, the comparison and percentage are omitted. This safeguard does not address all possible combinations of queries.
