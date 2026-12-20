<div align="center">

# ⚡ Utility Bill Decoder

**Turns a photo of a Pakistani electricity bill into clean, structured data — and answers questions about it.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Gemini](https://img.shields.io/badge/Google%20Gemini-Flash--Lite%20Vision-4285F4?logo=googlegemini&logoColor=white)
![Dependencies](https://img.shields.io/badge/Dependencies-0%20(standard%20library)-2ea44f)
![Output](https://img.shields.io/badge/Output-JSON%20·%20CSV-orange)

👩‍💻 **Built for Women Tech Quest 2026 — Build Track**

<img src="assets/bill_decoder_validator.gif" width="95%" alt="Validator demo turning messy model output into clean JSON">

<sub>Real output of <code>python source/demo_validate.py</code>: the validation layer cleaning a messy, made-up model response. Runs offline, no API key needed.</sub>

</div>

---

## 📌 At a glance

| 🏢 Providers | 🧾 Fields per bill | ❓ Questions per bill | 📦 Dependencies | 🔁 API calls per bill |
|:---:|:---:|:---:|:---:|:---:|
| K-Electric · LESCO · IESCO | 18 (with typed charge + tax lines) | 12, grounded in the bill | 0 — pure Python standard library | 4 (1 extraction + 3 Q&A batches) |

---

## ❗ The problem

Electricity bills in Pakistan are dense: dozens of numbers, mixed Urdu and English, small-print charge tables, FPA and quarterly adjustments, several taxes, and different layouts for every provider. Most people can't tell **why** their bill went up, and businesses that process bills still type the numbers in by hand.

## ✅ The solution

A command-line decoder that sends each bill image to a **Gemini Flash-Lite vision model** and returns:

- **Level 1 — structured data:** one schema-checked JSON object per bill (provider, tariff, readings, units, every charge and tax line, totals, arrears, due dates and late amounts).
- **Level 2 — answers:** plain-English answers to questions about each bill, like "How much did my usage change from last month?" or "What share of the bill is tax?", with the calculation shown.

---

## 🧠 How it works

```mermaid
flowchart LR
    A[🧾 Bill image<br>PNG / JPG] --> B[Gemini Flash-Lite<br>vision extraction]
    B --> C[Validator<br>types · enums · dates · provider]
    C --> D[(Level 1 CSV<br>one JSON per bill)]
    A --> E[Q&A in batches of 4<br>image + extracted JSON]
    C --> E
    E --> F[(Level 2 CSV<br>answer per question)]
    B -. cache .-> G[(.cache<br>resume after interruption)]
    E -. cache .-> G
```

### What makes it reliable

- **Reads, never guesses.** The prompt says to copy *printed* numbers exactly and return `null` for anything blank, covered or unreadable. Nothing is recalculated or rounded.
- **Strict validation after the model.**
  - Numbers are cleaned: `Rs.`, `PKR` and commas removed, and `CR` or `( )` turned into negative values.
  - Charge types are checked against 8 allowed values (energy, fixed, FPA, quarterly adjustment, and more), and tax types against 5 (GST, electricity duty, income tax, and more).
  - Dates must match `YYYY-MM` or `YYYY-MM-DD`.
  - The provider is cross-checked against the file name.
- **Deterministic output.** Temperature `0` plus JSON-only response mode.
- **Grounded answers.** Each question batch gets the original image as well as the extracted JSON, so it can use history tables that Level 1 doesn't store. Calculations show their working, and estimates are labelled.
- **Privacy by design.** The model is told never to return names, CNIC, addresses, or consumer, meter or account numbers.
- **Built for real APIs.** Exponential back-off on 429 and 5xx errors, a 110-second timeout, and a per-bill cache so an interrupted run picks up where it stopped. Results are saved after every bill.
- **Self-check before submitting.** `check_output.py` verifies column names, row counts, empty cells and the exact JSON schema.

### 🧾 Example output (Level 1)

For the guide's sample K-Electric bill (`KESC_0008`), the key values are:

```json
{
  "provider": "KE",
  "units_consumed": 151,
  "total_charges": 2860.62,
  "total_taxes": 569.62,
  "current_bill": 3430.24,
  "payable_after_due_date": 3716,
  "...": "plus tariff, load, dates, readings, every charge and tax line, arrears"
}
```

---

## 🗂️ Project structure

```
utility-bill-decoder/
├── source/
│   ├── main.py            # Extraction + Q&A pipeline (CLI)
│   ├── check_output.py    # Validates output CSVs
│   ├── demo_validate.py   # Offline demo of the validation layer
│   ├── requirements.txt   # Empty: standard library only
│   └── .env.example       # MODEL_NAME and API_KEY template
├── assets/                # README demo GIF
└── README.md
```

---

## 🚀 Run it locally

**Needs:** Python 3.11+ and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/AYSHA0021/utility-bill-decoder.git
cd utility-bill-decoder

cp source/.env.example source/.env     # then put your API key in source/.env (never commit it)
```

**0. Try the validator offline** (no API key):

```bash
python source/demo_validate.py
```

**1. Extract only** (any folder of bill images):

```bash
python source/main.py --bills path/to/bills --extract-only --out training-output
```

**2. Full run** (bill images + Level 1 and Level 2 CSV templates):

```bash
python source/main.py --bills test/bills \
  --level1-template test/csv/level1.csv \
  --level2-template test/csv/level2.csv \
  --out output

python source/check_output.py output
```

| Option | Meaning |
|---|---|
| `--bills` | Folder of `.png` / `.jpg` bills |
| `--level1-template` / `--level2-template` | CSV templates (bill IDs, questions) |
| `--extract-only` | Run Level 1 without templates |
| `--out` | Output folder (default `output`) |
| `--cache` | Cache folder for resumable runs (default `.cache`) |

---

## 🔐 Notes

- Bill images are sent to the Gemini API. Only process bills you're allowed to share.
- `source/.env` and `.cache/` are git-ignored. Never commit API keys.
- The model is limited to `gemini-3.1-flash-lite` or `gemini-3.5-flash-lite`, the models the competition allowed.
- **AI usage:** the only model called at runtime is Gemini Flash-Lite. ChatGPT helped while writing the code and docs. No OCR tools or invoice-extraction services are used.

---

## 👩‍💻 Author

**Aysha** — AI Engineer

[LinkedIn](https://www.linkedin.com/in/aysha-nazir-1bab46265/) · [GitHub](https://github.com/AYSHA0021)
