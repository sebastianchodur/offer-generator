# Offer Generator

Turns a customer's e-mail request into a priced, personalised offer. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o. (the same company as in [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents)), whose customers are the leads qualified there.

The language model reads the request, the catalog and what is known about the customer, and decides **what** to offer and **how to say it**. Everything that can be calculated is done in code: prices, discounts, transport, express surcharge, VAT and lead time. The model never writes an amount.

A salesperson reviews every draft in a web app, can change anything, and approves it. Only then are the PDF and the e-mail draft created. Nothing is sent automatically.

![Approval screen](docs/app.png)

The approved offer as PDF (request R4: a welded construction with powder coating and a material certificate, for a customer from the lead research):

![Example offer PDF](docs/example_offer.png)

PDF file: [`docs/example_offer.pdf`](docs/example_offer.pdf).

## How it works

```mermaid
flowchart LR
    Q[Customer request] --> R[Retrieval<br>catalog + terms]
    C[Customer profile<br>from lead research] --> L
    R --> L[Claude<br>structured draft]
    P[(prices.csv)] --> L
    L --> X{Codes in<br>price list?}
    X -.no, once.-> L
    X -->|yes| K[Pricing in code<br>discounts, transport,<br>express, VAT]
    K --> H[Salesperson<br>edits and approves]
    H --> O[PDF + e-mail draft<br>+ approval log]
```

1. **Retrieval** ([`rag.py`](rag.py)): the catalog (`catalog/*.md`: products, services, transport, terms, references) is split into 33 sections and embedded locally with fastembed (multilingual MiniLM, the same model as in [policy-rag-assistant](https://github.com/sebastianchodur/policy-rag-assistant)). The 6 sections closest to the request go to the model. With 33 chunks the index lives in memory; a database would add nothing.
2. **Draft** ([`offer.py`](offer.py)): one Claude call with structured output (Pydantic). The model returns price-list codes and quantities, the delivery country and number of deliveries, the requested lead time in weeks, a short introduction for this customer, technical notes and questions. The full price list (18 codes, without prices) is always in the prompt, so the model can only choose from it.
3. **Check:** a code that is not in the price list is sent back to the model once with the error. Any amount in the model's own text is flagged.
4. **Pricing** ([`pricing.py`](pricing.py)): unit prices from [`prices.csv`](prices.csv) and the rules from [`catalog/podmienky.md`](catalog/podmienky.md): volume discounts on serial parts (5 % from 500 pcs, 10 % from 2 000), express surcharge 15 %, handling fee under 300 €, free transport in Slovakia above 5 000 €, VAT 23 %.
5. **Approval** ([`app.py`](app.py), Streamlit): the salesperson sees the request, how the model understood it, and an editable draft: items and quantities (only codes from the price list can be chosen), delivery, express, introduction, notes and questions. Prices and lead time are recalculated on every change. Claude then drafts the cover e-mail (no amounts; the total and signature are added by code), the salesperson edits it, enters their name and approves.
6. **Output** ([`documents.py`](documents.py)): a PDF from an HTML template ([`templates/offer.html`](templates/offer.html)) rendered by headless Chromium through Playwright, and an `.eml` e-mail draft with the PDF attached, which opens as a draft in Apple Mail or Outlook. Each approval is logged to `results/approvals.jsonl` with who approved it and what they changed against the AI draft, for example `["expres zrušený", "KON-03: 1200 → 1500"]`. Over time this log shows how often the drafts need correcting and where.

The customers come from [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents): [`import_leads.py`](import_leads.py) reads its results and imports the 12 qualified companies, with their country, industry, priority and the quotes found on their websites. The model uses these quotes in the introduction.

The textual price list used for retrieval is generated from `prices.csv`, so the catalog text and the prices cannot drift apart.

## Results

Six test requests ([`data/requests.json`](data/requests.json)) from six customers qualified in the lead research, each with the expected items. They cover a volume discount, two deliveries, an urgent order, a custom welded construction with paint and a certificate, an order below the minimum and a product the company does not make (aluminium profiles).

| Version | All checks correct | Runs |
|---|---|---|
| 1. model chooses everything, transport included | 5 / 6 | 1 |
| 2. transport added in code | 6 / 6, then 5 / 6 | 2 |
| 3. express decided in code as well | 6 / 6 every time | 4 |

Checks per request: same codes and quantities, express recognised correctly, the unavailable product mentioned in the questions, no amounts in the model's text. Six offers take about 40 s and about 26,000 input and 7,000 output tokens on Claude Haiku 5.5, under 1 US cent.

What changed between versions:

- **Version 1** left out transport for the customer who asked for two deliveries, while its own note said "we charge transport for each of the 2 deliveries". The model now only says where to deliver and how many times; code adds the right transport item.
- **Version 2** once treated "first delivery in 3 weeks" as express, although 3 weeks is the standard lead time for serial parts. The model now only extracts the requested number of weeks; code compares it with the standard lead time of the items in the offer.

The pattern is the same as in the earlier projects: the model is good at reading and writing, rules that can be written as code should be code.

Generating the first PDF showed one more case. The model wrote notes about the lead time and asked the customer whether they wanted express delivery, while the code had already added the express surcharge: the model does not know what the code decided. The prompt now tells it to leave lead time, express, transport and payment terms out of its text, because the template fills them in. The evaluation after this change was again 6 / 6.

[`tests/`](tests) has 16 unit tests: pricing rules, transport and express, the PDF template (totals, HTML escaping of model text) and the e-mail draft (PDF attached, total line).

## Running it

```bash
uv sync
cp .env.example .env          # Anthropic API key
uv run playwright install chromium   # once, for PDF output
uv run streamlit run app.py   # approval screen
uv run offer.py R2            # one offer as Markdown, written to offers/R2.md
uv run evaluate.py            # all six requests with checks
uv run pytest                 # pricing, offer rules, PDF and e-mail
uv run import_leads.py        # refresh customers from lead-research-agents
uv run rag.py "nerez do chemickej prevádzky"   # what retrieval finds
```

## Data

Everything is fictional: the company, the catalog, the prices and the customers. The customer profiles in [`data/clients.json`](data/clients.json) come from the results of the lead research project (name, country, industry and the quotes found on their websites).

## Stack

Python 3.13, uv, Anthropic API (Claude Haiku 5.5, structured outputs), fastembed, NumPy, Pydantic, Streamlit, Jinja2, Playwright (HTML to PDF), pytest.
