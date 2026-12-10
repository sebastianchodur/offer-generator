"""
Generates a personalised offer from a client's request.

  1. Retrieval: catalog sections relevant to the request (rag.py).
  2. Claude reads the request, what is known about the client (from the lead
     research in lead-research-agents) and the catalog, and returns a
     structured draft: which price-list codes and quantities, where and when to
     deliver, an introduction, technical notes, questions and what is not offered.
  3. Code prices the draft (pricing.py). The model never writes a price:
     an unknown code or a problem in its text (texts.py) is sent back to it
     once, and what remains is shown to the salesperson.
  4. The offer is written as Markdown to offers/<request>.md.

Run:  uv run offer.py R2        (requests are in data/requests.json)
"""

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from pricing import PricedOffer, price
from rag import load_prices, retrieve
from texts import count, text_problems, tidy, without_terms

load_dotenv()
MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
EXPRESS_WEEKS = 2                # the shortest lead time in catalog/podmienky.md
MAX_KG_PER_DELIVERY = 1500       # heavier transport is priced individually, catalog/doprava.md


class Item(BaseModel):
    code: str = Field(description="kód z cenníka, napr. KON-03")
    quantity: float = Field(description="množstvo v jednotke cenníka")
    reason: str = Field(description="ktorá časť dopytu túto položku žiada")


class Draft(BaseModel):
    understanding: str = Field(description="čo zákazník chce, vlastnými slovami, vrátane množstiev, termínu a miesta")
    items: list[Item] = Field(description="výrobky a služby z cenníka, ktorých množstvo je v dopyte; bez dopravy")
    # the sentence first, the value after: without it the model sometimes missed that the customer picks the goods up
    delivery_quote: str | None = Field(description="doslovná časť dopytu o mieste dodania alebo vyzdvihnutí; null, ak v ňom nie je")
    delivery_country: str | None = Field(
        description="krajina, v ktorej leží miesto z delivery_quote, celým názvom po slovensky; null, ak miesto v dopyte nie je")
    delivery: Literal["Slovensko", "Česko", "Rakúsko", "iná krajina", "osobný odber"] = Field(
        description="kam dodať: miesto dodania z dopytu, inak sídlo zákazníka; "
                    "osobný odber, ak si zákazník tovar vyzdvihne sám")
    deliveries: int = Field(description="počet dodávok, ktoré zákazník chce; ak nič neuvádza, 1")
    requested_weeks: int | None = Field(
        description="do koľkých týždňov od objednávky zákazník chce tovar; 'súrne' bez čísla = 2; null, ak termín neuvádza")
    introduction: str = Field(description="2 až 3 vety úvodu ponuky pre tohto zákazníka, bez cien")
    technical_notes: list[str] = Field(description="odporúčania z katalógu k materiálu, povrchu, lehotám; bez cien")
    questions: list[str] = Field(
        description="najviac 3 otázky na údaj, ktorý v dopyte chýba a bez ktorého sa nedá vyrobiť alebo naceniť")
    not_offered: list[str] = Field(
        description="čo zákazník žiada a my to nerobíme, jedna veta na vec; prázdne, ak robíme všetko")

    def texts(self) -> str:
        return "\n".join([self.introduction, *self.technical_notes, *self.questions, *self.not_offered])


SYSTEM = """Si obchodník firmy Modelová výroba s. r. o. a píšeš cenovú ponuku, ktorú dostane zákazník.

Pravidlá:
- Položky vyberaj len z CENNÍKA, každú podľa jej kódu. Množstvo zadávaj v jednotke cenníka.
- Čo v cenníku nie je, do položiek nedávaj. Ak to zákazník žiada, napíš do not_offered, že to neponúkame.
- Položku bez množstva v dopyte do items nedávaj, množstvo si neodhaduj a opýtaj sa naň v questions.
- Dopravu do položiek nedávaj. Vyplň delivery (krajina dodania) a deliveries (počet dodávok), dopravu doplní systém.
- Povrchovú úpravu pridaj len vtedy, keď ju zákazník žiada a diel ju nemá v základnej cene (pozri katalóg).
- Nepíš žiadne ceny ani sumy, cenu vypočíta systém z cenníka.
- Úvod napíš pre konkrétneho zákazníka: nadviaž na jeho dopyt a nič si nevymýšľaj.
  O našej firme píš len to, čo je v katalógu. Neopisuj zákazníkovi jeho vlastnú firmu a nepíš, čo o ňom vieme. Z profilu použi iba plán alebo stavbu,
  ktorej sa dopyt týka. Ak taká nie je, úvod iba poďakuje a povie, čo ponúkame.
- V questions sa nepýtaj na to, čo zákazník už napísal, ani na potvrdenie toho, čo je v ponuke, ani na termín. Radšej žiadna otázka
  ako zbytočná.
- Dodaciu lehotu, expres, dopravu a platobné podmienky nepíš ani do poznámok, ani do otázok: systém ich doplní
  podľa termínu, ktorý zákazník chce. Do technical_notes patria len odporúčania k materiálu, povrchu a vyhotoveniu.
- Píš po slovensky s diakritikou, vykaj s malým písmenom (vás, vám), vecne, krátkymi vetami, bez superlatívov
  a bez fráz o tešení sa na spoluprácu."""


def load(name: str) -> list[dict]:
    return json.loads(Path(f"data/{name}.json").read_text(encoding="utf-8"))


def price_list_text() -> str:
    return "\n".join(f"{p['code']}: {p['name']} (jednotka: {p['unit']})" for p in load_prices().values())


def ask(messages: list[dict]) -> tuple[Draft, object]:
    response = anthropic.Anthropic().messages.parse(model=MODEL, max_tokens=4000, output_config={"effort": "low"},
                                     system=SYSTEM, messages=messages, output_format=Draft)
    return response.parsed_output, response


def standard_weeks(codes: list[str]) -> int:
    """Lead times from catalog/podmienky.md: serial parts 3 weeks, welded parts and constructions 5 weeks."""
    return 5 if any(c.startswith(("RAM", "POD", "ZAK", "HRI")) for c in codes) else 3


def is_express(draft: Draft) -> bool:
    weeks = draft.requested_weeks
    return bool(draft.items) and weeks is not None and weeks < standard_weeks([i.code for i in draft.items])


def transport_note(draft: Draft) -> str | None:
    """Why transport cannot be priced from the price list, or None if it can."""
    if draft.delivery == "iná krajina":
        return "Cena neobsahuje dopravu. Mimo Slovenska, Česka a Rakúska ju naceníme individuálne."
    construction_kg = sum(i.quantity for i in draft.items if i.code == "ZAK-01")     # the only item sold by weight
    if draft.delivery != "osobný odber" and construction_kg > MAX_KG_PER_DELIVERY * max(1, draft.deliveries):
        return "Cena neobsahuje dopravu. Zásielku nad 1,5 t na dodávku naceníme individuálne."
    return None


def with_transport(draft: Draft) -> list[tuple[str, float]]:
    """Transport is added in code from the delivery country: the model only says where and how many times.
    The same code listed twice becomes one line, so the volume discount counts the whole quantity."""
    merged: dict[str, float] = {}
    for i in draft.items:
        if not i.code.startswith("DOP-"):
            merged[i.code] = merged.get(i.code, 0) + i.quantity
    items = list(merged.items())
    if items and draft.delivery != "osobný odber" and not transport_note(draft):
        items.append(("DOP-SK" if draft.delivery == "Slovensko" else "DOP-CZAT", max(1, draft.deliveries)))
    return items


def price_draft(draft: Draft, express: bool) -> PricedOffer:
    """Prices the draft and adds the notes the customer needs to read the price correctly."""
    priced = price(with_transport(draft), express=express)
    if draft.items:
        if note := transport_note(draft):
            priced.notes.append(note)
        if draft.requested_weeks is not None and draft.requested_weeks < EXPRESS_WEEKS:
            priced.notes.append(f"Požadovaný termín nevieme splniť, najkratšie dodanie je do {EXPRESS_WEEKS} týždňov.")
    return priced


def problems(draft: Draft) -> list[str]:
    """What the model has to correct: codes outside the price list, quantities and its own text."""
    out = [f"kód {i.code} nie je v cenníku, vynechaj ho" for i in draft.items if i.code not in load_prices()]
    out += [f"množstvo pri {i.code} musí byť kladné, inak položku vynechaj a opýtaj sa" for i in draft.items if i.quantity <= 0]
    return out + text_problems(draft.texts())


def delivery_from_country(draft: Draft) -> str:
    """The named country decides the transport rate: the model sometimes put a German city under Austria."""
    if draft.delivery == "osobný odber" or not draft.delivery_country:
        return draft.delivery
    country = {"Slovenská republika": "Slovensko", "Česká republika": "Česko"}.get(draft.delivery_country, draft.delivery_country)
    return country if country in ("Slovensko", "Česko", "Rakúsko") else "iná krajina"


def clean(draft: Draft) -> Draft:
    """What code can correct without asking the model again."""
    lists = {f: [tidy(t) for t in without_terms(getattr(draft, f))] for f in ("technical_notes", "questions", "not_offered")}
    return draft.model_copy(update={"introduction": tidy(draft.introduction),
                                    "delivery": delivery_from_country(draft), **lists})


def draft_offer(request: dict, customer: dict) -> dict:
    found = retrieve(request["text"], k=6)
    context = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in found)
    user = (f"ZÁKAZNÍK (z výskumu leadov):\n{json.dumps(customer, ensure_ascii=False, indent=1)}\n\n"
            f"DOPYT ZÁKAZNÍKA:\n{request['text']}\n\nCENNÍK (kódy a jednotky):\n{price_list_text()}\n\n"
            f"Z KATALÓGU A PODMIENOK:\n{context}")
    messages = [{"role": "user", "content": user}]
    draft, resp = ask(messages)
    draft = clean(draft)
    tokens = [resp.usage.input_tokens, resp.usage.output_tokens]
    first_problems = problems(draft)
    if first_problems:                            # one correction round, the model sees its own mistakes
        messages += [{"role": "assistant", "content": draft.model_dump_json()},
                     {"role": "user", "content": "Kontrola našla v návrhu chyby. Oprav ich, ostatné nechaj. O oprave v ponuke nepíš.\n- "
                                                 + "\n- ".join(first_problems)}]
        draft, resp = ask(messages)
        draft = clean(draft)
        tokens = [tokens[0] + resp.usage.input_tokens, tokens[1] + resp.usage.output_tokens]
    express = is_express(draft)
    return {"request": request, "customer": customer, "draft": draft, "priced": price_draft(draft, express),
            "express": express, "sources": sorted({c["source"] for c in found}), "first_problems": first_problems,
            "text_problems": text_problems(draft.texts()), "tokens_in": tokens[0], "tokens_out": tokens[1]}


def eur(x: float) -> str:
    return f"{x:,.2f} €".replace(",", " ").replace(".", ",")


def discount(pct: int) -> str:
    return "zdarma" if pct == 100 else f"{pct} %" if pct else ""


def lead_time(p: PricedOffer, express: bool) -> str:
    if express:
        return "do 2 týždňov od objednávky (expres, podľa kapacity)"
    if standard_weeks([l.code for l in p.lines]) == 5:
        return "5 týždňov od schválenia výkresu"
    return "3 týždne od objednávky"


def to_markdown(result: dict, number: str, today: date | None = None) -> str:
    today = today or date.today()
    d, p, c = result["draft"], result["priced"], result["customer"]
    rows = [f"| {l.code} | {l.name} | {count(l.quantity, l.unit)} | {eur(l.unit_price)} | "
            f"{discount(l.discount_pct)} | {eur(l.total)} |" for l in p.lines]
    extra = []
    if p.express_fee:
        extra.append(f"| | Príplatok za expresné dodanie 15 % | | | | {eur(p.express_fee)} |")
    if p.handling_fee:
        extra.append(f"| | Manipulačný poplatok (objednávka pod 300 €) | | | | {eur(p.handling_fee)} |")
    head = [
        f"# Cenová ponuka {number}", "",
        f"**Pre:** {c['name']}  ",
        f"**Od:** Modelová výroba s. r. o., Žilina (fiktívna firma)  ",
        f"**Dátum:** {today:%d. %m. %Y}  ",
        f"**Platnosť do:** {today + timedelta(days=30):%d. %m. %Y}", "",
        d.introduction, "",
    ]
    priced = [
        "| Kód | Položka | Množstvo | Jedn. cena | Zľava | Spolu |", "|---|---|---|---|---|---|",
        *rows, *extra, "",
        f"**Spolu bez DPH:** {eur(p.subtotal)}  ",
        f"**DPH 23 %:** {eur(p.vat)}  ",
        f"**Spolu s DPH:** {eur(p.total)}", "",
        f"**Dodacia lehota:** {lead_time(p, result['express'])}  ",
        "**Platobné podmienky:** splatnosť 30 dní, pri prvej objednávke záloha 30 %.", "",
    ] if p.lines else ["Cenu doplníme, keď budeme poznať množstvo.", ""]
    lines = head + priced
    if d.technical_notes:
        lines += ["## Poznámky k riešeniu", *[f"- {n}" for n in d.technical_notes], ""]
    if p.notes:
        lines += ["## K cene a dodaniu", *[f"- {n}" for n in p.notes], ""]
    if d.not_offered:
        lines += ["## Čo neponúkame", *[f"- {n}" for n in d.not_offered], ""]
    if d.questions:
        lines += ["## Prosíme o doplnenie", *[f"- {q}" for q in d.questions], ""]
    return "\n".join(lines)


def run(request_id: str) -> dict:
    request = next(r for r in load("requests") if r["id"] == request_id)
    customer = next(c for c in load("clients") if c["id"] == request["client"])
    result = draft_offer(request, customer)
    out = Path("offers")
    out.mkdir(exist_ok=True)
    (out / f"{request_id}.md").write_text(to_markdown(result, f"MV-2026-{request_id}"), encoding="utf-8")
    return result


if __name__ == "__main__":
    r = run(sys.argv[1] if len(sys.argv) > 1 else "R1")
    print(Path(f"offers/{r['request']['id']}.md").read_text(encoding="utf-8"))
    print(f"zdroje: {', '.join(r['sources'])} | problémy v texte: {r['text_problems'] or 'žiadne'} | "
          f"tokeny {r['tokens_in']}/{r['tokens_out']}")
