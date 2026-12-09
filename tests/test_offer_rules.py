"""Checks the parts of the offer that code decides instead of the model: transport and express delivery."""

from offer import Draft, Item, is_express, with_transport


def draft(items, delivery="Slovensko", deliveries=1, weeks=None):
    return Draft(understanding="", items=[Item(code=c, quantity=q, reason="") for c, q in items],
                 delivery=delivery, deliveries=deliveries, requested_weeks=weeks,
                 introduction="", technical_notes=[], questions=[])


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
