"""
Imports the qualified leads from lead-research-agents into data/clients.json.

The lead research writes results/agents_hard.json (verdict, priority, evidence
quotes per company); country, industry and headcount come from its ground
truth file. Only qualified companies become customers here.

Run:  uv run import_leads.py [path to lead-research-agents]
"""

import json
import sys
from pathlib import Path

p4 = Path(sys.argv[1] if len(sys.argv) > 1 else "../lead-research-agents")
results = json.loads((p4 / "results/agents_hard.json").read_text(encoding="utf-8"))["companies"]
facts = {t["id"]: t["facts"] for t in json.loads((p4 / "data/ground_truth_hard.json").read_text(encoding="utf-8"))}

clients = [{"id": r["id"], "name": r["name"], "country": facts[r["id"]]["country"],
            "industry": facts[r["id"]]["industry"], "employees": facts[r["id"]]["employees"],
            "priority": r["priority"], "evidence": r["evidence"]}
           for r in results if r["qualified"]]
clients.sort(key=lambda c: (c["priority"] != "vysoká", c["id"]))
Path("data/clients.json").write_text(json.dumps(clients, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"{len(clients)} kvalifikovaných firiem -> data/clients.json "
      f"({sum(c['priority'] == 'vysoká' for c in clients)} s vysokou prioritou)")
