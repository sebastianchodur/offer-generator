"""
Imports the qualified leads from lead-research-agents into data/clients.json.

Everything comes from results/agents_hard.json, that is from what the agents
found on the company's website: name, country, industry, headcount, priority
and quotes. The answer key of that project is not used. Only qualified
companies approved by the Reviewer become customers here.

Run:  uv run import_leads.py [path to lead-research-agents]
"""

import json
import sys
from pathlib import Path


def to_clients(companies: list[dict]) -> list[dict]:
    clients = [{"id": c["id"], "name": c["facts"]["company_name"], "country": c["facts"]["country"],
                "industry": c["facts"]["industry"], "employees": c["facts"]["employees"],
                "priority": c["priority"], "evidence": c["evidence"]}
               for c in companies if c["qualified"] and c["approved"]]
    return sorted(clients, key=lambda c: (c["priority"] != "vysoká", c["id"]))


if __name__ == "__main__":
    project = Path(sys.argv[1] if len(sys.argv) > 1 else "../lead-research-agents")
    clients = to_clients(json.loads((project / "results/agents_hard.json").read_text(encoding="utf-8"))["companies"])
    Path("data/clients.json").write_text(json.dumps(clients, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(clients)} kvalifikovaných firiem -> data/clients.json "
          f"({sum(c['priority'] == 'vysoká' for c in clients)} s vysokou prioritou)")
