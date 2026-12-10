"""Checks the parts of the offer that code decides instead of the model: transport, express, notes and corrections."""

from types import SimpleNamespace as NS

import pytest

import offer
from offer import Draft, Item, is_express, price_draft, with_transport


def draft(items, delivery="Slovensko", deliveries=1, weeks=None, intro="", not_offered=(), country=None):
    return Draft(understanding="", items=[Item(code=c, quantity=q, reason="") for c, q in items],
                 delivery_quote=None, delivery_country=country, delivery=delivery, deliveries=deliveries, requested_weeks=weeks,
                 introduction=intro, technical_notes=[], questions=[], not_offered=list(not_offered))


def test_transport_by_country_and_count():
    assert with_transport(draft([("KON-02", 2500)], "Česko", 2))[-1] == ("DOP-CZAT", 2)
    assert with_transport(draft([("KON-01", 50)], "Slovensko"))[-1] == ("DOP-SK", 1)


def test_pickup_has_no_transport():
    assert with_transport(draft([("KON-01", 50)], "osobný odber")) == [("KON-01", 50)]


def test_transport_from_model_is_ignored():
    assert with_transport(draft([("KON-01", 50), ("DOP-CZAT", 3)], "Slovensko")) == [("KON-01", 50), ("DOP-SK", 1)]


def test_express_depends_on_standard_lead_time():
    assert not is_express(draft([("KON-02", 2500)], weeks=3))      # serial parts: 3 weeks is standard
    assert is_express(draft([("KON-02", 2500)], weeks=2))
    assert is_express(draft([("RAM-01", 20)], weeks=4))            # welded parts: standard is 5 weeks
    assert not is_express(draft([("RAM-01", 20)], weeks=None))


def test_same_item_twice_is_one_line_with_the_right_discount():
    d = draft([("KON-02", 200), ("KON-02", 350)], "osobný odber")
    assert with_transport(d) == [("KON-02", 550)]
    assert price_draft(d, False).lines[0].discount_pct == 5


def test_transport_outside_the_price_list_is_left_out_and_explained():
    abroad = price_draft(draft([("NER-02", 600)], "iná krajina"), False)
    assert abroad.transport == 0 and "neobsahuje dopravu" in abroad.notes[0]
    heavy = price_draft(draft([("ZAK-01", 3200)], "Česko", 2), False)
    assert heavy.transport == 0 and "1,5 t" in heavy.notes[0]
    assert price_draft(draft([("ZAK-01", 3000)], "Česko", 2), False).transport == 420


def test_named_country_decides_the_transport_rate():
    def decided(delivery, country):
        return offer.delivery_from_country(draft([("NER-02", 600)], delivery, country=country))
    assert decided("Rakúsko", "Nemecko") == "iná krajina"
    assert decided("Rakúsko", "Česká republika") == "Česko"
    assert decided("Rakúsko", None) == "Rakúsko"
    assert decided("osobný odber", "Slovensko") == "osobný odber"


def test_request_without_quantity_has_no_price():
    empty = draft([], "Rakúsko", weeks=1)
    priced = price_draft(empty, is_express(empty))
    assert priced.total == 0 and priced.lines == [] and priced.notes == []


def test_impossible_lead_time_is_stated():
    assert "nevieme splniť" in price_draft(draft([("POD-01", 4)], weeks=1), True).notes[0]
    assert price_draft(draft([("POD-01", 4)], weeks=2), True).notes == []


@pytest.fixture
def answers(monkeypatch):
    """answers(draft, draft) makes the model return these drafts; gives back what it was asked."""
    def use(*drafts):
        left, asked = list(drafts), []

        def ask(messages):
            asked.append(messages[-1]["content"])
            return left.pop(0), NS(usage=NS(input_tokens=1, output_tokens=1))
        monkeypatch.setattr(offer, "ask", ask)
        monkeypatch.setattr(offer, "retrieve", lambda text, k: [])
        return asked
    return use


def test_model_gets_one_chance_to_correct(answers):
    asked = answers(draft([("ALU-99", 5)], intro="Tešíme sa na spoluprácu."), draft([("KON-01", 5)], intro="Ďakujeme."))
    result = offer.draft_offer({"text": "x"}, {})
    assert len(asked) == 2 and "ALU-99" in asked[1] and "Tešíme sa na" in asked[1]
    assert result["text_problems"] == [] and result["priced"].lines[0].code == "KON-01"


def test_made_up_code_never_gets_a_price(answers):
    answers(draft([("ALU-99", 5)]), draft([("ALU-99", 5)]))
    with pytest.raises(KeyError):
        offer.draft_offer({"text": "x"}, {})


def test_points_about_terms_are_dropped_without_asking_again(answers):
    asked = answers(draft([("KON-01", 5)], not_offered=["Dopravu do Nemecka neponúkame.", "Montáž nerobíme."]))
    assert offer.draft_offer({"text": "x"}, {})["draft"].not_offered == ["Montáž nerobíme."]
    assert len(asked) == 1
