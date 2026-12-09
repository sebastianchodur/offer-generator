# Offer Generator

Turns a customer's e-mail request into a priced, personalised offer. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o. (the same company as in [lead-research-agents](https://github.com/sebastianchodur/lead-research-agents)), whose customers are the leads qualified there.

The language model reads the request, the catalog and what is known about the customer, and decides **what** to offer and **how to say it**. Everything that can be calculated is done in code: prices, discounts, transport, express surcharge, VAT and lead time. The model never writes an amount.

Work in progress: PDF output, an e-mail draft and approval by a salesperson come next.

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
    K --> O[Offer<br>Markdown]
```

1. **Retrieval** ([`rag.py`](rag.py)): the catalog (`catalog/*.md`: products, services, transport, terms, references) is split into 33 sections and embedded locally with fastembed (multilingual MiniLM, the same model as in [policy-rag-assistant](https://github.com/sebastianchodur/policy-rag-assistant)). The 6 sections closest to the request go to the model. With 33 chunks the index lives in memory; a database would add nothing.
2. **Draft** ([`offer.py`](offer.py)): one Claude call with structured output (Pydantic). The model returns price-list codes and quantities, the delivery country and number of deliveries, the requested lead time in weeks, a short introduction for this customer, technical notes and questions. The full price list (18 codes, without prices) is always in the prompt, so the model can only choose from it.
3. **Check:** a code that is not in the price list is sent back to the model once with the error. Any amount in the model's own text is flagged.
4. **Pricing** ([`pricing.py`](pricing.py)): unit prices from [`prices.csv`](prices.csv) and the rules from [`catalog/podmienky.md`](catalog/podmienky.md): volume discounts on serial parts (5 % from 500 pcs, 10 % from 2 000), express surcharge 15 %, handling fee under 300 €, free transport in Slovakia above 5 000 €, VAT 23 %.
5. **Output:** a Markdown offer with a table, totals, lead time, payment terms, notes and questions. Example: [`offers/R2.md`](offers/R2.md).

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

The pattern is the same as in the earlier projects: the model is good at reading and writing, rules that can be written as code should be code. [`tests/`](tests) has 12 unit tests for these rules.

## Running it

```bash
uv sync
cp .env.example .env          # Anthropic API key
uv run offer.py R2            # one offer, written to offers/R2.md
uv run evaluate.py            # all six requests with checks
uv run pytest                 # pricing and offer rules
uv run rag.py "nerez do chemickej prevádzky"   # what retrieval finds
```

## Data

Everything is fictional: the company, the catalog, the prices and the customers. The customer profiles in [`data/clients.json`](data/clients.json) come from the results of the lead research project (name, country, industry and the quotes found on their websites).

## Stack

Python 3.13, uv, Anthropic API (Claude Haiku 5.5, structured outputs), fastembed, NumPy, Pydantic, pytest.
