"""Checks the PDF template and the e-mail draft without calling the model."""

import email
from email import policy
from datetime import date

from documents import full_body, qty, render_html, to_eml
from offer import Draft, Item, with_transport
from pricing import price


def result(intro="Dobrý deň."):
    d = Draft(understanding="", items=[Item(code="KON-02", quantity=2500, reason="")], delivery="Česko",
              deliveries=2, requested_weeks=None, introduction=intro, technical_notes=[], questions=["Výkres?"])
    return {"draft": d, "priced": price(with_transport(d)), "express": False,
            "customer": {"name": "Test s. r. o.", "country": "Česko"}, "request": {"text": ""}}


def test_html_has_totals_and_terms():
    html = render_html(result(), "MV-TEST", "Ján", today=date(2026, 12, 9))
    assert "15 525,00 €" in html          # 2500 x 6.90 x 0.90
    assert "10 %" in html and "Výkres?" in html and "08. 01. 2027" in html


def test_html_escapes_model_text():
    assert "<script>" not in render_html(result("<script>x</script>"), "MV-TEST", "Ján")


def test_quantity_format():
    assert qty(2500) == "2 500" and qty(1.5) == "1,5"


def test_eml_has_pdf_and_total(tmp_path):
    pdf = tmp_path / "MV-TEST.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    r = result()
    path = to_eml("Ponuka MV-TEST", full_body("Dobrý deň,", r, "Ján"), pdf, tmp_path / "MV-TEST.eml")
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    assert [p.get_filename() for p in msg.walk() if p.get_filename()] == ["MV-TEST.pdf"]
    assert "s DPH" in msg.get_body(("plain",)).get_content()
