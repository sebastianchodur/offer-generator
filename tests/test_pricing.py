"""Checks the pricing rules against hand-calculated examples."""

import pytest

from pricing import price


def test_volume_discounts():
    o = price([("KON-03", 499), ("KON-02", 500), ("KON-01", 2000)])
    assert [l.discount_pct for l in o.lines] == [0, 5, 10]
    assert o.lines[1].total == pytest.approx(500 * 6.90 * 0.95)
    assert o.lines[2].total == pytest.approx(2000 * 2.80 * 0.90)


def test_no_discount_on_welded_parts():
    assert price([("RAM-02", 3000)]).lines[0].discount_pct == 0


def test_express_excludes_transport():
    o = price([("RAM-01", 20), ("DOP-SK", 1)], express=True)
    assert o.goods == 960.0
    assert o.express_fee == 144.0
    assert o.subtotal == 960.0 + 144.0 + 120.0


def test_handling_fee_for_small_order():
    o = price([("KON-01", 50), ("DOP-SK", 1)])
    assert o.goods == 140.0
    assert o.handling_fee == 40.0
    assert o.subtotal == 140.0 + 40.0 + 120.0


def test_free_transport_in_slovakia_only_above_limit():
    sk = price([("RAM-02", 30), ("DOP-SK", 1)])          # 5 550 €
    cz = price([("RAM-02", 30), ("DOP-CZAT", 1)])
    assert sk.transport == 0 and cz.transport == 210.0


def test_vat():
    o = price([("POD-01", 2)])          # 520 €, above the minimum order
    assert o.vat == pytest.approx(520 * 0.23)
    assert o.total == pytest.approx(520 * 1.23)


def test_unknown_code_is_rejected():
    with pytest.raises(KeyError):
        price([("ALU-01", 10)])


def test_custom_construction_minimum():
    o = price([("ZAK-01", 20)])
    assert o.lines[0].quantity == 50 and o.notes
