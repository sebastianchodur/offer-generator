"""Customers come only from what the lead research found and approved."""

from import_leads import to_clients


def company(cid, **changes):
    return {"id": cid, "name": "z kľúča odpovedí", "qualified": True, "approved": True, "priority": "bežná", "evidence": ["citát"],
            "facts": {"company_name": f"Firma {cid}", "country": "Česko", "industry": "stavby", "employees": 25}} | changes


def test_only_qualified_and_approved_high_priority_first():
    clients = to_clients([company("H1"), company("H2", qualified=False), company("H3", approved=False), company("H4", priority="vysoká")])
    assert [c["id"] for c in clients] == ["H4", "H1"]
    assert clients[1] | {"evidence": []} == {"id": "H1", "name": "Firma H1", "country": "Česko", "industry": "stavby", "employees": 25,
                                             "priority": "bežná", "evidence": []}
