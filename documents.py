"""
Turns an approved offer into the files a salesperson sends: a PDF (HTML
template rendered by headless Chromium through Playwright) and an e-mail
draft (.eml with the PDF attached). Nothing is sent; the .eml opens as a
draft in Apple Mail or Outlook.

The e-mail is put together from the reviewed offer, so it cannot promise
anything that is not in the PDF.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from offer import discount, eur, lead_time
from texts import count

TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                        autoescape=select_autoescape(["html"]))


def render_html(result: dict, number: str, approved_by: str, today: date | None = None) -> str:
    today = today or date.today()
    return TEMPLATES.get_template("offer.html").render(
        number=number, customer=result["customer"], draft=result["draft"], priced=result["priced"],
        lead_time=lead_time(result["priced"], result["express"]), approved_by=approved_by,
        today=f"{today:%d. %m. %Y}", valid_until=f"{today + timedelta(days=30):%d. %m. %Y}", eur=eur, count=count, discount=discount)


# printed in the page margin, so a full page does not push it to an empty second one
FOOTER = """<div style="width:100%; margin:0 18mm; font:7.5pt Helvetica, Arial, sans-serif; color:#666">
Modelová výroba s. r. o. je fiktívna firma vytvorená pre ukážkový projekt. Ponuka nie je záväzná.</div>"""


def to_pdf(html: str, path: Path) -> Path:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(path=str(path), format="A4", print_background=True,
                 display_header_footer=True, header_template="<span></span>", footer_template=FOOTER,
                 margin={"top": "18mm", "bottom": "20mm", "left": "18mm", "right": "18mm"})
        browser.close()
    return path


@dataclass
class Email:
    subject: str
    body: str


def write_email(result: dict, number: str) -> Email:
    """Built from the reviewed offer without a second model call. When the model wrote the e-mail, it once
    promised assembly and a structural calculation that the attached offer said the company does not do."""
    d, p = result["draft"], result["priced"]
    intro = re.sub(r"^Dobrý deň[,.!]?\s*", "", d.introduction)
    parts = ["Dobrý deň,", re.sub(r"^Ďakujeme", "ďakujeme", intro)]
    if p.lines:
        goods = [f"- {count(l.quantity, l.unit)}: {l.name}" for l in p.lines if not l.code.startswith("DOP-")]
        parts += [f"V prílohe posielame ponuku {number}:\n" + "\n".join(goods),
                  " ".join([f"Dodacia lehota: {lead_time(p, result['express'])}.", *p.notes])]
    parts.append(" ".join(d.not_offered))
    if d.questions:
        parts.append("Prosíme vás ešte o doplnenie:\n" + "\n".join(f"{n}. {q}" for n, q in enumerate(d.questions, 1)))
    if not p.lines:
        parts.append("Ponuku s cenou pošleme, keď budeme mať tieto údaje.")
    subject = f"Cenová ponuka {number}" if p.lines else f"Doplnenie k dopytu {number}"
    return Email(subject, "\n\n".join(part for part in parts if part))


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
