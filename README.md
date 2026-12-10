# Offer Generator

Turns a customer's e-mail request into a priced, personalised offer. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o. (the same company as in [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents)), whose customers are the leads qualified there.

The language model reads the request, the catalog and what is known about the customer, and decides **what** to offer and **how to say it**. Everything that can be calculated is done in code: prices, discounts, transport, express surcharge, VAT and lead time. The model never writes an amount.

A salesperson reviews every draft in a web app, can change anything, and approves it. Only then are the PDF and the e-mail draft created. Nothing is sent automatically.

![Screen recording: from a customer's request to an approved offer](docs/demo.gif)

A recording of the real app, 73 seconds, no sound. The app is in Slovak, the captions are in English. Click it for full size, or [download the sharper MP4](https://github.com/sebastianchodur/offer-generator/raw/main/docs/demo.mp4) (2.5 MB). Still image: [`docs/app.png`](docs/app.png).

The approved offer as PDF (request R9: the customer wants machine stands within a week, including assembly and a structural calculation, which the company does not do):

![Example offer PDF](docs/example_offer.png)

PDF file: [`docs/example_offer.pdf`](docs/example_offer.pdf).

## How it works

```mermaid
flowchart LR
    Q[Customer request] --> R[Retrieval<br>catalog + terms]
    C[Customer profile<br>from lead research] --> L
    R --> L[Claude<br>structured draft]
    P[(prices.csv)] --> L
    L --> X{Codes and<br>text OK?}
    X -.no, once.-> L
    X -->|yes| K[Pricing in code<br>discounts, transport,<br>express, VAT]
    K --> H[Salesperson<br>edits and approves]
    H --> O[PDF + e-mail draft<br>+ approval log]
```

1. **Retrieval** ([`rag.py`](rag.py)): the catalog (`catalog/*.md`: products, services, transport, terms, references) is split into 33 sections and embedded locally with fastembed (multilingual MiniLM, the same model as in [policy-rag-assistant](https://github.com/sebastianchodur/policy-rag-assistant)). The 6 sections closest to the request go to the model. With 33 chunks the index lives in memory; a database would add nothing.
2. **Draft** ([`offer.py`](offer.py)): one Claude call with structured output (Pydantic). The model returns price-list codes and quantities, the delivery country and number of deliveries, the requested lead time in weeks, a short introduction, technical notes, questions and what the company does not offer. An item without a quantity in the request is not guessed, the model asks for it. The full price list (18 codes, without prices) is always in the prompt, so the model can only choose from it.
3. **Check** ([`texts.py`](texts.py)): a code outside the price list, an amount, an empty phrase or a missing accent in the model's text is sent back to it once. What has only one possible correction is fixed by code. Anything left is shown to the salesperson.
4. **Pricing** ([`pricing.py`](pricing.py)): unit prices from [`prices.csv`](prices.csv) and the rules from [`catalog/podmienky.md`](catalog/podmienky.md): volume discounts on serial parts (5 % from 500 pcs, 10 % from 2 000), express surcharge 15 %, handling fee under 300 €, free transport in Slovakia above 5 000 €, VAT 23 %. Transport to other countries and custom constructions over 1.5 t per delivery are left out of the price, with a note in the offer.
5. **Approval** ([`app.py`](app.py), Streamlit): the salesperson sees the request, how the model understood it, and an editable draft: items and quantities (only codes from the price list can be chosen), delivery, express, introduction, notes and questions. Prices and lead time are recalculated on every change. The cover e-mail is put together from the reviewed offer; the salesperson edits it, enters their name and approves. If the offer changes after the e-mail was written, approval is blocked until the e-mail is written again. Without a priced item there is no PDF, only an e-mail text with the questions.
6. **Output** ([`documents.py`](documents.py)): a PDF from an HTML template ([`templates/offer.html`](templates/offer.html)) rendered by headless Chromium through Playwright, and an `.eml` e-mail draft with the PDF attached, which opens as a draft in Apple Mail or Outlook. Each approval is logged to `results/approvals.jsonl` with who approved it and what they changed against the AI draft, for example `["expres zrušený", "KON-03: 1200 → 1500"]`. Over time this log shows how often the drafts need correcting and where.

The customers come from [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents): [`import_leads.py`](import_leads.py) imports the 12 qualified companies with what the agents found on their websites: name, country, industry, headcount, priority and quotes. It does not read that project's answer key.

The textual price list used for retrieval is generated from `prices.csv`, so the catalog text and the prices cannot drift apart.

## Results

Twelve test requests ([`data/requests.json`](data/requests.json)) from twelve customers qualified in the lead research, each with the expected items. The first six cover a volume discount, two deliveries, an urgent order, a custom construction, an order below the minimum and a product the company does not make. The other six are less clear: no quantity, delivery to Germany, an impossible deadline together with services the company does not do, text without accents and pickup by the customer, one product split between two buildings, and a corrected quantity with galvanizing given by weight per piece.

| Version | Requests | All checks correct | Runs |
|---|---|---|---|
| 1. model chooses everything, transport included | 6 | 5 | 1 |
| 2. transport added in code | 6 | 6, then 5 | 2 |
| 3. express decided in code as well | 6 | 6 every time | 4 |
| 3. the same version on the larger set | 12 | 10, then 9 | 2 |
| 4. current | 12 | 12 every time | 4 |

Checks per request: same codes and quantities, express recognised correctly, missing or unavailable things mentioned, no amounts, listed phrases or terms in the model's text. Twelve offers take about 20 s (4 at a time) and about 62,000 input and 12,000 output tokens on Claude Haiku 5.5, a little over 1 US cent.

What changed between versions:

- **Version 1** left out transport for the customer who asked for two deliveries, while its own note said "we charge transport for each of the 2 deliveries". The model now only says where to deliver and how many times; code adds the right transport item.
- **Version 2** once treated "first delivery in 3 weeks" as express, although 3 weeks is the standard lead time for serial parts. The model now only extracts the requested number of weeks; code compares it with the standard lead time of the items in the offer.
- **Version 3** charged transport when there was nothing to deliver, used the Austrian rate for Munich and once missed that the customer picks the goods up. The model now copies the sentence about delivery and names the country; code chooses the rate.

### Correct items, wrong e-mail

The cover e-mail used to be written by a second model call. The checks passed, but reading the twelve e-mails showed one that promised assembly and a structural calculation, while the attached offer said the company does neither. Stricter instructions in the prompt only moved the problem elsewhere. The e-mail is now built by code from the offer the salesperson has reviewed, so the two start from the same facts.

### Limits

- The requests were written for this project, and the app was improved on the same set. Real use would need a test on past requests and the offers actually sent.
- The text check knows amounts, a list of phrases and common missing accents. It does not find every grammar mistake, an unnecessary question or a technical claim that goes beyond the catalog. That is why the salesperson reads the text before approving.
- Only custom constructions are sold by weight, so the 1.5 t limit per delivery is not checked for other products.

[`tests/`](tests) has 50 tests that do not call the model: pricing, transport, express and text rules, the correction round, the import, the PDF template, the e-mail and the approval screen from request to log.

## Data

Everything is fictional: the company, the catalog, the prices and the customers. The customer profiles in [`data/clients.json`](data/clients.json) come from the results of the lead research project (name, country, industry, headcount, priority and quotes).

## Running it

```bash
uv sync
cp .env.example .env          # Anthropic API key
uv run playwright install chromium   # once, for PDF output
uv run streamlit run app.py   # approval screen
uv run offer.py R2            # one offer as Markdown, written to offers/R2.md
uv run evaluate.py            # all twelve requests with checks
uv run pytest                 # 50 tests, no API key needed
uv run import_leads.py        # refresh customers from lead-research-agents
uv run rag.py "nerez do chemickej prevádzky"   # what retrieval finds
```

## Project structure

```
app.py                  approval screen (Streamlit)
offer.py                draft from Claude, transport and express rules
pricing.py              prices, discounts, fees, VAT
texts.py                checks of the model's text
documents.py            PDF and e-mail draft
templates/offer.html    PDF template
rag.py                  search in the catalog
import_leads.py         customers from lead-research-agents
evaluate.py             12 test requests with expected items
catalog/, prices.csv    catalog, terms and price list
data/                   customers and test requests
offers/, results/       offers and checks from the last evaluation
tests/                  50 tests without API calls
```

## Stack

Python 3.13, uv, Anthropic API (Claude Haiku 5.5, structured outputs), fastembed, NumPy, Pydantic, Streamlit, Jinja2, Playwright (HTML to PDF), pytest.

## Related projects

Part of a series of automation projects for a manufacturing company, all with fictional data or test websites:

- [invoice-data-pipeline](https://github.com/sebastianchodur/invoice-data-pipeline): reads PDF invoices with an LLM, validates them and loads them into PostgreSQL with a dashboard
- [policy-rag-assistant](https://github.com/sebastianchodur/policy-rag-assistant): answers questions about internal policies with citations (RAG)
- [price-monitor-agent](https://github.com/sebastianchodur/price-monitor-agent): a browser agent that checks prices in online shops every day
- [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents): three agents that read company websites and pick suitable customers
