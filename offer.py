"""
Generates a personalised offer from a client's request.

  1. Retrieval: catalog sections relevant to the request (rag.py).
  2. Claude reads the request, what is known about the client (from the lead
     research in lead-research-agents) and the catalog, and returns a
     structured draft: which price-list codes and quantities, express or not,
     a personal introduction, technical recommendations and questions.
  3. Code prices the draft (pricing.py). The model never writes a price:
     an unknown code is sent back to it once, and any amount in its text is
     flagged.
  4. The offer is written as Markdown to offers/<request>.md.

Run:  uv run offer.py R2        (requests are in data/requests.json)
"""

import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from typing import Literal

from pydantic import BaseModel, Field

from pricing import PricedOffer, price
from rag import load_prices, retrieve

load_dotenv()
MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
MONEY = re.compile(r"\d[\d\s.,]*\s?(€|eur\b|EUR\b)")


class Item(BaseModel):
    code: str = Field(description="kód z cenníka, napr. KON-03")
    quantity: float = Field(description="množstvo v jednotke cenníka")
    reason: str = Field(description="ktorá časť dopytu túto položku žiada")


class Draft(BaseModel):
    understanding: str = Field(description="čo zákazník chce, vlastnými slovami, vrátane množstiev, termínu a miesta")
    items: list[Item] = Field(description="výrobky a služby z cenníka, bez dopravy")
    delivery: Literal["Slovensko", "Česko", "Rakúsko", "osobný odber"] = Field(
        description="kam dodať: miesto dodania z dopytu, inak sídlo zákazníka")
    deliveries: int = Field(description="počet dodávok, ktoré zákazník chce; ak nič neuvádza, 1")
    requested_weeks: int | None = Field(
        description="do koľkých týždňov od objednávky zákazník chce tovar; 'súrne' bez čísla = 2; null, ak termín neuvádza")
    introduction: str = Field(description="2 až 3 vety úvodu ponuky pre tohto zákazníka, bez cien")
    technical_notes: list[str] = Field(description="odporúčania z katalógu k materiálu, povrchu, lehotám; bez cien")
    questions: list[str] = Field(description="čo treba od zákazníka doplniť alebo čo neponúkame")


SYSTEM = """Si obchodník firmy Modelová výroba s. r. o. a pripravuješ podklad pre cenovú ponuku.

Pravidlá:
- Položky vyberaj len z CENNÍKA, každú podľa jej kódu. Množstvo zadávaj v jednotke cenníka.
- Čo v cenníku nie je, do položiek nedávaj. Napíš to do questions (že to neponúkame, prípadne čo odporúčame).
- Dopravu do položiek nedávaj. Vyplň delivery (krajina dodania) a deliveries (počet dodávok), dopravu doplní systém.
- Povrchovú úpravu pridaj len vtedy, keď ju zákazník žiada a diel ju nemá v základnej cene (pozri katalóg).
- Nepíš žiadne ceny ani sumy, cenu vypočíta systém z cenníka.
- Úvod napíš pre konkrétneho zákazníka: využi, čo o ňom vieme (odvetvie, plány, novinky), ale nič si nevymýšľaj.
  O našej firme píš len to, čo je v katalógu. Nepíš, čo je pre zákazníka „kľúčové“ ani čo „vieme“ o jeho potrebách.
- questions sú len otázky na zákazníka (čo doplniť, čo potvrdiť) alebo veta, že niečo neponúkame.
- Dodaciu lehotu, expres, dopravu a platobné podmienky nepíš ani do poznámok, ani do otázok: systém ich doplní
  podľa termínu, ktorý zákazník chce. Do technical_notes patria len odporúčania k materiálu, povrchu a vyhotoveniu.
- Píš po slovensky, vykaj, vecne, bez superlatívov."""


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
    return weeks is not None and weeks < standard_weeks([i.code for i in draft.items])


def with_transport(draft: Draft) -> list[tuple[str, float]]:
    """Transport is added in code from the delivery country: the model only says where and how many times."""
    items = [(i.code, i.quantity) for i in draft.items if not i.code.startswith("DOP-")]
    if draft.delivery != "osobný odber":
        items.append(("DOP-SK" if draft.delivery == "Slovensko" else "DOP-CZAT", max(1, draft.deliveries)))
    return items


def draft_offer(request: dict, customer: dict) -> dict:
    found = retrieve(request["text"], k=6)
    context = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in found)
    user = (f"ZÁKAZNÍK (z výskumu leadov):\n{json.dumps(customer, ensure_ascii=False, indent=1)}\n\n"
            f"DOPYT ZÁKAZNÍKA:\n{request['text']}\n\nCENNÍK (kódy a jednotky):\n{price_list_text()}\n\n"
            f"Z KATALÓGU A PODMIENOK:\n{context}")
    messages = [{"role": "user", "content": user}]
    draft, resp = ask(messages)
    tokens = [resp.usage.input_tokens, resp.usage.output_tokens]
    retried = False
    unknown = [i.code for i in draft.items if i.code not in load_prices()]
    if unknown:                                   # one correction round, the model sees its own mistake
        retried = True
        messages += [{"role": "assistant", "content": draft.model_dump_json()},
                     {"role": "user", "content": f"Kódy {', '.join(unknown)} nie sú v cenníku. Oprav položky, "
                                                 "čo v cenníku nie je, presuň do questions."}]
        draft, resp = ask(messages)
        tokens = [tokens[0] + resp.usage.input_tokens, tokens[1] + resp.usage.output_tokens]
    express = is_express(draft)
    priced = price(with_transport(draft), express=express)
    text = " ".join([draft.introduction, *draft.technical_notes, *draft.questions])
    return {"request": request, "customer": customer, "draft": draft, "priced": priced, "express": express,
            "sources": sorted({c["source"] for c in found}), "money_in_text": MONEY.findall(text),
            "retried": retried, "tokens_in": tokens[0], "tokens_out": tokens[1]}


def eur(x: float) -> str:
    return f"{x:,.2f} €".replace(",", " ").replace(".", ",")


def lead_time(p: PricedOffer, express: bool) -> str:
    if express:
        return "do 2 týždňov od objednávky (expres, podľa kapacity)"
    if standard_weeks([l.code for l in p.lines]) == 5:
        return "5 týždňov od schválenia výkresu"
    return "3 týždne od objednávky"


def to_markdown(result: dict, number: str, today: date | None = None) -> str:
    today = today or date.today()
    d, p, c = result["draft"], result["priced"], result["customer"]
    rows = [f"| {l.code} | {l.name} | {l.quantity:g} {l.unit} | {eur(l.unit_price)} | "
            f"{str(l.discount_pct) + ' %' if l.discount_pct else ''} | {eur(l.total)} |" for l in p.lines]
    extra = []
    if p.express_fee:
        extra.append(f"| | Príplatok za expresné dodanie 15 % | | | | {eur(p.express_fee)} |")
    if p.handling_fee:
        extra.append(f"| | Manipulačný poplatok (objednávka pod 300 €) | | | | {eur(p.handling_fee)} |")
    lines = [
        f"# Cenová ponuka {number}", "",
        f"**Pre:** {c['name']}  ",
        f"**Od:** Modelová výroba s. r. o., Žilina (fiktívna firma)  ",
        f"**Dátum:** {today:%d. %m. %Y}  ",
        f"**Platnosť do:** {today + timedelta(days=30):%d. %m. %Y}", "",
        d.introduction, "",
        "| Kód | Položka | Množstvo | Jedn. cena | Zľava | Spolu |", "|---|---|---|---|---|---|",
        *rows, *extra, "",
        f"**Spolu bez DPH:** {eur(p.subtotal)}  ",
        f"**DPH 23 %:** {eur(p.vat)}  ",
        f"**Spolu s DPH:** {eur(p.total)}", "",
        f"**Dodacia lehota:** {lead_time(p, result['express'])}  ",
        "**Platobné podmienky:** splatnosť 30 dní, pri prvej objednávke záloha 30 %.", "",
    ]
    if d.technical_notes:
        lines += ["## Poznámky k riešeniu", *[f"- {n}" for n in d.technical_notes], ""]
    if p.notes:
        lines += ["## Výpočet ceny", *[f"- {n}" for n in p.notes], ""]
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
    print(f"zdroje: {', '.join(r['sources'])} | sumy v texte modelu: {r['money_in_text'] or 'žiadne'} | "
          f"tokeny {r['tokens_in']}/{r['tokens_out']}")
