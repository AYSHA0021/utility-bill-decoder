<div align="center">

# ⚡ Utility Bill Decoder

**An AI assistant that reads Pakistani electricity bills and explains them in plain English or Urdu.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Web%20app-009688?logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/Google%20Gemini-Flash--Lite%20Vision-4285F4?logo=googlegemini&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-21%20passing-2ea44f)
![Providers](https://img.shields.io/badge/Bills-K--Electric%20·%20LESCO%20·%20IESCO-orange)

👩‍💻 **Built for Women Tech Quest 2026 — Build Track**

<img src="assets/bill_ui_demo.gif" width="95%" alt="Utility Bill Decoder web app demo">

<sub>Real recording of the web app: upload → reading the bill → overview → plain-language explanation → ask a question → bill check → batch run (10 bills, 120 answers).</sub>

</div>

---

## 📌 At a glance

| 🧾 Bills | 🔍 Self-check | 🧮 Numbers in answers | 🔁 LLM calls per bill | ✅ Batch result (10 test bills) |
|:---:|:---:|:---:|:---:|:---:|
| K-Electric · LESCO · IESCO (photos, scans, screenshots) | 9 arithmetic checks + targeted re-read | Calculated by Python, never guessed | 3–4 | 120 answers, both CSVs valid, 91% average bill check |

---

## ❗ The problem

Pakistani electricity bills are dense: dozens of numbers, mixed Urdu and English, FPA and quarterly adjustments, several taxes, credits and arrears, and a different layout for every provider. Most people can't tell **why** their bill went up or how much they would save by paying on time.

## ✅ The solution

Upload a photo of the bill and the app:

1. 📸 **Reads every line** with a vision model (Level 1 JSON with every charge, tax, reading and date).
2. 🔍 **Checks the bill's own math** (lines add up, readings match units, bill + arrears = payable…) and re-reads only the fields that fail.
3. 💡 **Explains it** — insights such as late-payment savings, usage versus your history and tax share, a "where your money goes" chart, and a plain-language summary in **English or Urdu**.
4. 💬 **Answers questions** (typed or by voice) using exact numbers computed in Python, with "Show the math" under each answer.
5. 📊 **Batch mode** fills the competition Level 1 and Level 2 CSVs and validates them.

---

## Quick start: one command

```bash
python run.py
```

On Windows you can also double-click `start.bat` (on Mac/Linux: `./start.sh`).

The first run does everything automatically:
1. creates a private Python environment in `.venv` and installs the exact package versions from `requirements.txt`;
2. asks for your API key once (input hidden) and saves it in `.env` on your computer only;
3. makes one tiny test call to confirm the key and model work (if `gemini-3.5-flash-lite` is not available for your key, it switches to `gemini-3.1-flash-lite` automatically);
4. starts the web app and opens it in your browser.

Later runs skip straight to step 3 and start in a few seconds.

| Command | What it does |
|---|---|
| `python run.py` | Open the web app |
| `python run.py batch` | Fill `output/level1.csv` and `output/level2.csv` from `test/bills/` and `test/csv/` (add your own bills and CSV templates there), then validate them |
| `python run.py zip` | Build the checked submission ZIP (adds `demo.mp4` / `.mov` / `.webm` from this folder if present). Only code and text files go into `source/`; images such as the logo and sample bills are left out, as the portal requires |
| `python run.py key` | Change the saved API key |
| `python run.py test` | Run the offline tests |

To use a different allowed model, edit `MODEL_PROVIDER` and `MODEL_NAME` in `.env` (see the comments in `.env.example`).

### Manual setup (alternative)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then set API_KEY
python server.py            # web app at http://127.0.0.1:8000
python cli.py run --bills test/bills --csv test/csv --out output
```

**Other commands**

```bash
python cli.py extract path/to/KESC_0008.png                        # Level 1 JSON + bill check for one image
python cli.py ask path/to/KESC_0008.png "How much of my bill is taxes?"
python cli.py check --out output --csv test/csv                    # validate the CSVs again
python cli.py clear-cache                                          # forget cached model results
python -m pytest -q tests                                          # offline tests, no API key needed
python scripts/make_submission.py --csv test/csv --demo demo.mp4   # build and check the ZIP
```

---

> **Not included in this repo:** the competition bill images and CSV templates, and the event logo. Add your own bills to `samples/` or `test/bills/` to try it.

---

## How it works

```
bill image
  │  Pillow: fix phone rotation, upscale small screenshots, auto-contrast
  ▼
[LLM call 1: read]     the vision model returns the Level 1 fields + "extras"
  │                    (usage history, rates, late-payment options, notices translated from Urdu)
  ▼
[Python: normalise]    "Rs. 19,964" → 19964, "38209CR" → -38209, dates → ISO, valid enum types,
  │                    zero lines skipped, subtotal rows removed, subsidies negative
  ▼
[Python: bill check]   9 checks: lines add up to subtotals, readings match units,
  │                    charges + taxes = bill, bill + arrears = payable, dates in order...
  ▼
[LLM call 2: re-read]  only if a check fails: the model looks again at the fields involved.
  │                    The reading that passes more checks is kept. Values are never
  │                    "corrected" to make the math work.
  ├──► level1.csv
  ▼
[LLM call 3: plan]     for each question, the model writes calculation expressions,
  │                    e.g. count_above(history_units, 200)
  ▼
[Python: calculate]    a safe whitelisted calculator (ast, no eval) runs them, plus 22
  │                    standard figures (tax share, cost per unit, averages, late fee...)
  ▼
[LLM call 4: answer]   all 12 questions for a bill in one call, using the verified numbers
  │                    and the bill image. Estimates labelled, missing data stated, English only.
  ▼
privacy scrub → level2.csv
```

### Design decisions

- **The model reads, Python counts.** LLMs are excellent at reading messy, tilted, partly-Urdu bills and poor at arithmetic. Every number in an answer (averages, percentages, counts, differences) comes from Python. The web app shows this under each answer as "Show the math".
- **Self-checking extraction.** Bills contain their own arithmetic. That is used to spot misreads and trigger one targeted re-read, rather than blindly running extraction twice.
- **Few calls.** Only 3 to 4 calls per bill (about 40 for the 10 test bills), which fits the Gemini free tier of 15 requests per minute.
- **Insights without an LLM call.** Recommendations are rule-based Python over the extracted values, so they are instant, free, consistent and can never invent a number. They are also passed to the answering model, so advice questions ("How can I lower my bill?") get grounded answers.
- **Provider-specific layout guidance** in the prompt, based on the training bills. For example, LESCO and IESCO print one combined tax amount, so `taxes` is `[]`; "Total FPA" is informational only; "39411 / 2" arrears means 39411; "NOT TO BE PAID" means `null`.
- **The guide's rules are enforced in code**, not just requested in the prompt: numbers not strings, credits negative, zero lines skipped, highest late amount, all fields always present.

### Reliability and error handling

- A shared rate limiter, plus retries with exponential back-off for rate limits, timeouts and malformed JSON.
- If a bill fails completely, it still gets a valid all-null JSON and a clear fallback answer, so a batch never stops and no cell is ever empty.
- If the model skips a question, a second call asks only for the missing ones.
- A disk cache keyed by image hash, provider, model and prompt version, so re-runs are instant and free, and changing the model or a prompt automatically invalidates old results.
- A privacy scrubber removes CNIC numbers and reference, account or meter numbers from any free text.
- The model and key are validated at start-up, with clear messages in the CLI and the web app.

### Web app features

- Light and dark mode (follows your system setting, remembers your choice).
- The bill is split into clear sections: Overview, Insights, Charges, Usage, Ask, Bill check and Data.
- Overview: the amount to pay with a due-date countdown ring, key-number tiles (units with change vs last month, bill with tax share, all-in cost per unit, arrears or credit), the top three insights, a bill-split donut and a plain-language summary.
- Branding: a logo placed at `web/brand/logo.png` (or `.svg`) appears in the header automatically; the name comes from `APP_NAME` in `.env`.
- Batch run has one-click presets for the competition test data and the practice data.

- Drag-and-drop upload or a sample gallery, with a scanning animation while the bill is read.
- The amount to pay, a days-left counter, and the extra cost of paying late.
- **Insights for you**: personalised recommendations computed from the bill's own numbers, each with a severity (act now, worth a look, good news, good to know), a plain explanation, and a "What you can do" action. They cover: the late-payment saving, unpaid arrears or carried-forward credit, peak demand (MDI) above the sanctioned load, usage compared with your own history, being close to or just over a unit limit printed on the bill, a look-ahead to next month using last year's history (labelled as an estimate), the tax share, fuel and quarterly adjustments, fixed charges, subsidies and the net-metering benefit. "Ask about this" sends any insight to the chat.
- "Where your money goes": every charge and tax as a share of the bill (charges in blue tones, taxes in warm tones, credits in green).
- A usage history chart with the current month highlighted and the average line.
- A "What if I use less?" slider: a labelled estimate using only this bill's own average energy rate and tax ratio.
- A plain-language explanation in **English or Urdu**.
- Ask anything, by typing or **by voice** (English or Urdu speech), with "Show the math" under each answer.
- A bill check tab with a score and a pass, warning or fail result for each check.
- Extracted fields as a table or raw JSON, with copy and download buttons.
- A batch page that fills the competition CSVs, with live progress, validation and downloads.

### Project layout

```
app/config.py     settings from .env, allowed-model check
app/llm.py        one interface for Anthropic, Google and OpenAI: rate limit, retries, JSON parsing
app/imaging.py    image clean-up
app/prompts.py    all prompts (PROMPT_VERSION is part of the cache key)
app/schema.py     Level 1 schema and normalisation rules
app/validate.py   bill check (arithmetic and sanity checks)
app/extract.py    Level 1 pipeline with the targeted re-read
app/facts.py      variables and standard figures for Level 2
app/insights.py   customer insights and recommendations (rule-based, no LLM call)
app/calc.py       safe expression calculator
app/answer.py     Level 2 pipeline (plan → calculate → answer) and the summary
app/privacy.py    personal-identifier scrubber
app/pipeline.py   batch CSV generation
app/checker.py    output CSV validation
app/mock.py       offline mock model for tests only (MODEL_PROVIDER=mock)
run.py            one-command launcher: environment, packages, API key, connection check, commands
start.bat / start.sh   double-click starters
server.py         FastAPI web server
web/              the web app (HTML, CSS, JavaScript; no build step)
cli.py            command line
scripts/make_submission.py   builds and checks the submission ZIP
tests/            offline tests
samples/          put a few bill images here to show them in the gallery (not included)
```

---

## AI usage

| Category | Used |
|---|---|
| **LLM used by the solution** | One model at a time, chosen in `.env`. Submitted run: `MODEL_PROVIDER` / `MODEL_NAME` as stated in `.env.example` (default `google` / `gemini-3.5-flash-lite`). The code also supports the other allowed models: `claude-haiku-4-5`, `gemini-3.1-flash-lite`, `gpt-4.1-mini`, `gpt-5-mini`. No other model can be configured. |
| **APIs** | Google Gemini API (Google AI Studio) through the `google-genai` SDK. The Anthropic Messages API and OpenAI Chat Completions API are supported through their official SDKs, used only if selected in `.env`. |
| **Where the LLM is used** | Reading the bill image (Level 1), the targeted re-read when the bill check fails, planning calculations for questions, writing answers, and the plain-language English or Urdu summary in the web app. Insights and recommendations are computed in Python without an LLM. |
| **Other services** | None. No OCR service and no invoice or receipt extraction service (no Azure, Textract or Mindee). |
| **Local OCR / ML libraries** | None. Pillow is used only for image clean-up (rotation, resizing, contrast). |
| **Browser features** | The web app's optional voice input uses the browser's built-in Web Speech API. It is not part of the scored pipeline. |
| **AI tools used to write the code** | Claude (Anthropic) via claude.ai, as a coding assistant for writing and reviewing the code, prompts and README. |

---

## Limitations

- Values hidden under grey boxes or unreadable in the photo are returned as `null` on purpose, as the guide requires.
- On net-metering bills with several meter registers, `previous_reading` and `current_reading` come from the first printed row.
- The "What if" saving is an estimate based on the bill's average energy rate. It does not model tariff slab changes.


---

## 👩‍💻 Author

**Aysha** — AI Engineer

[LinkedIn](https://www.linkedin.com/in/aysha-nazir-1bab46265/) · [GitHub](https://github.com/AYSHA0021)
