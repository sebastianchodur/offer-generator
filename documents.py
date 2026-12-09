"""
Turns an approved offer into the files a salesperson sends: a PDF (HTML
template rendered by headless Chromium through Playwright) and an e-mail
draft (.eml with the PDF attached). Nothing is sent; the .eml opens as a
draft in Apple Mail or Outlook.

The e-mail text is written by Claude from the approved offer, without amounts:
the totals line is added by code.
"""

from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

import anthropic
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel, Field

from offer import MODEL, MONEY, eur, lead_time

TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                        autoescape=select_autoescape(["html"]))


def qty(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") if float(x).is_integer() else f"{x:g}".replace(".", ",")


def render_html(result: dict, number: str, approved_by: str, today: date | None = None) -> str:
    today = today or date.today()
    return TEMPLATES.get_template("offer.html").render(
        number=number, customer=result["customer"], draft=result["draft"], priced=result["priced"],
        lead_time=lead_time(result["priced"], result["express"]), approved_by=approved_by,
        today=f"{today:%d. %m. %Y}", valid_until=f"{today + timedelta(days=30):%d. %m. %Y}", eur=eur, qty=qty)


def to_pdf(html: str, path: Path) -> Path:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(path=str(path), format="A4", print_background=True,
                 margin={"top": "18mm", "bottom": "20mm", "left": "18mm", "right": "18mm"})
        browser.close()
    return path


class Email(BaseModel):
    subject: str = Field(description="predmet e-mailu, s číslom ponuky")
    body: str = Field(description="text e-mailu bez podpisu a bez súm; odseky oddelené prázdnym riadkom, "
                                  "každá otázka na samostatnom riadku s číslom")


EMAIL_SYSTEM = """Píšeš sprievodný e-mail k cenovej ponuke firmy Modelová výroba s. r. o. Ponuka ide v prílohe ako PDF.
- Oslov zákazníka „Dobrý deň,“ a poďakuj za dopyt.
- Jednou-dvoma vetami zhrň, čo ponúkame, a uveď dodaciu lehotu.
- Ak sú otázky na zákazníka, vypíš ich ako číslovaný zoznam a popros o odpoveď.
- Žiadne ceny ani sumy, celkovú cenu doplní systém. Žiadny podpis, doplní ho systém.
- Najviac 120 slov, po slovensky, vykaj, vecne, bez superlatívov a bez fráz o tešení sa na spoluprácu."""


def write_email(result: dict, number: str) -> tuple[Email, list[str]]:
    d, p = result["draft"], result["priced"]
    facts = (f"Číslo ponuky: {number}\nZákazník: {result['customer']['name']}\nDopyt zákazníka: {result['request']['text']}\n"
             f"Položky: {'; '.join(f'{l.quantity:g} {l.unit} {l.name}' for l in p.lines if not l.code.startswith('DOP-'))}\n"
             f"Dodacia lehota: {lead_time(p, result['express'])}\nOtázky na zákazníka: {d.questions or 'žiadne'}")
    response = anthropic.Anthropic().messages.parse(
        model=MODEL, max_tokens=2000, output_config={"effort": "low"}, system=EMAIL_SYSTEM,
        messages=[{"role": "user", "content": facts}], output_format=Email)
    email = response.parsed_output
    return email, MONEY.findall(email.subject + " " + email.body)


def full_body(email_body: str, result: dict, approved_by: str) -> str:
    p = result["priced"]
    return (f"{email_body.strip()}\n\nCelková cena podľa ponuky: {eur(p.subtotal)} bez DPH ({eur(p.total)} s DPH).\n\n"
            f"S pozdravom\n{approved_by}\nModelová výroba s. r. o.")


def to_eml(subject: str, body: str, pdf: Path, path: Path) -> Path:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["To"] = ""                               # the salesperson fills in the address
    msg["X-Unsent"] = "1"                        # Outlook opens it as a draft
    msg.set_content(body)
    msg.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf", filename=pdf.name)
    path.write_bytes(bytes(msg))
    return path
