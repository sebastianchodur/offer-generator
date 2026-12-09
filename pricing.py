"""
Prices the offer in code, never in the language model: unit prices come from
prices.csv and the rules from catalog/podmienky.md and catalog/doprava.md.

  - volume discount for KON and NER items: 5 % from 500 pcs, 10 % from 2 000 pcs (per item)
  - express delivery: +15 % of production and services (not transport)
  - handling fee 40 € if goods and services are below 300 €
  - transport in Slovakia free when goods and services exceed 5 000 €
  - VAT 23 %
"""

from dataclasses import dataclass, field

from rag import load_prices

VAT = 0.23
EXPRESS = 0.15
MIN_ORDER, HANDLING_FEE = 300.0, 40.0
FREE_SK_TRANSPORT_FROM = 5000.0


@dataclass
class Line:
    code: str
    name: str
    unit: str
    quantity: float
    unit_price: float
    discount_pct: int
    total: float


@dataclass
class PricedOffer:
    lines: list[Line]
    goods: float                 # production and services after volume discounts
    express_fee: float
    handling_fee: float
    transport: float
    subtotal: float              # without VAT
    vat: float
    total: float
    notes: list[str] = field(default_factory=list)


def volume_discount(code: str, quantity: float) -> int:
    if not code.startswith(("KON-", "NER-")):
        return 0
    return 10 if quantity >= 2000 else 5 if quantity >= 500 else 0


def price(items: list[tuple[str, float]], express: bool = False) -> PricedOffer:
    """items: (code, quantity). Unknown codes raise KeyError, so a made-up product cannot get into an offer."""
    prices = load_prices()
    lines, notes = [], []
    for code, qty in items:
        if code not in prices:
            raise KeyError(f"Kód {code} nie je v cenníku")
        if qty <= 0:
            raise ValueError(f"Množstvo pri {code} musí byť kladné")
        p = prices[code]
        if code == "ZAK-01" and qty < 50:
            notes.append("ZAK-01 má minimum 50 kg, množstvo zvýšené na 50 kg.")
            qty = 50
        disc = volume_discount(code, qty)
        total = round(qty * p["price_eur"] * (1 - disc / 100), 2)
        lines.append(Line(code, p["name"], p["unit"], qty, p["price_eur"], disc, total))

    goods = round(sum(l.total for l in lines if not l.code.startswith("DOP-")), 2)
    transport_lines = [l for l in lines if l.code.startswith("DOP-")]
    if goods > FREE_SK_TRANSPORT_FROM:
        for l in transport_lines:
            if l.code == "DOP-SK":
                l.total, l.discount_pct = 0.0, 100
                notes.append("Doprava na Slovensku zdarma (objednávka nad 5 000 €).")
    transport = round(sum(l.total for l in transport_lines), 2)
    express_fee = round(goods * EXPRESS, 2) if express else 0.0
    handling = HANDLING_FEE if 0 < goods < MIN_ORDER else 0.0
    if handling:
        notes.append(f"Hodnota tovaru je pod {MIN_ORDER:.0f} €, účtuje sa manipulačný poplatok {HANDLING_FEE:.0f} €.")
    subtotal = round(goods + express_fee + handling + transport, 2)
    vat = round(subtotal * VAT, 2)
    return PricedOffer(lines, goods, express_fee, handling, transport, subtotal, vat, round(subtotal + vat, 2), notes)
