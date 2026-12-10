"""The approval screen from request to approval, with a prepared draft instead of Claude."""

import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import documents
import offer
from test_offer_rules import draft

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app(monkeypatch, tmp_path):
    shutil.copytree(ROOT / "data", tmp_path / "data")
    monkeypatch.chdir(tmp_path)                       # offers/ and the approval log are written here

    def draft_offer(request, customer):
        d = draft([("KON-03", 100)], "Česko", intro="Ďakujeme za dopyt.")
        return {"request": request, "customer": customer, "draft": d, "priced": offer.price_draft(d, False), "express": False,
                "sources": ["konzoly.md"], "first_problems": [], "text_problems": [], "tokens_in": 1, "tokens_out": 1}

    def to_pdf(html, path):
        path.write_bytes(b"%PDF-1.4")
        return path

    monkeypatch.setattr(offer, "draft_offer", draft_offer)
    monkeypatch.setattr(documents, "to_pdf", to_pdf)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    at.selectbox[0].select("R6").run()
    return click(at, "Pripraviť návrh")


def button(at, label):
    return next(b for b in at.button if b.label == label)


def click(at, label):
    button(at, label).click().run()
    assert not at.exception
    return at


def field(elements, label):
    return next(e for e in elements if e.label == label)


def warnings(at):
    return " ".join(w.value for w in at.warning)


def approve(at):
    click(at, "Napísať návrh e-mailu")
    field(at.text_input, "Schvaľuje (meno obchodníka)").input("Ján").run()
    return click(at, "Schváliť a vytvoriť PDF")


def log():
    return [json.loads(line) for line in Path("results/approvals.jsonl").read_text().splitlines()]


def test_approval_needs_email_and_name(app):
    assert button(app, "Schváliť a vytvoriť PDF").disabled
    approve(app)
    assert "je schválená" in app.success[0].value
    assert log()[0]["approved_by"] == "Ján" and log()[0]["changes"] == []
    assert len(list(Path("offers").glob("*.eml"))) == 1


def test_change_after_the_email_blocks_approval(app):
    click(app, "Napísať návrh e-mailu")
    field(app.text_input, "Schvaľuje (meno obchodníka)").input("Ján").run()
    field(app.selectbox, "Dodanie").select("osobný odber").run()
    assert button(app, "Schváliť a vytvoriť PDF").disabled and "Napíšte e-mail znova" in warnings(app)
    approve(app)
    assert log()[0]["changes"] == ["dodanie upravené"]


def test_change_after_approval_is_not_shown_as_approved(app):
    approve(app)
    field(app.text_area, "Úvod").input("Iný úvod.").run()
    assert not app.success and "Po schválení" in warnings(app)


def test_other_customer_selected_later_does_not_change_the_log(app):
    customer = field(app.selectbox, "Zákazník z výskumu leadov")
    customer.select_index(0).run()
    assert "patrí k pôvodnému" in warnings(app)
    approve(app)
    assert log()[0]["client"] == "H11" and log()[0]["request"] == "R6"


def test_bad_text_is_pointed_out(app):
    field(app.text_area, "Úvod").input("Cena je len 100 €.").run()
    assert "suma v texte" in warnings(app)
