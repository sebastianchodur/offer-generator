"""
Runs all requests in data/requests.json and compares the drafted items with the
expected ones. Checks per request:

  items     the same price-list codes with the same quantities
  express   express delivery recognised (or not) correctly
  asks      when a product is not offered, the questions mention it
  no money  the model's own text contains no amounts (prices come from code)

Also writes every offer to offers/ and the results to results/eval.json.

Run:  uv run evaluate.py
"""

import json
import time
from pathlib import Path

from offer import load, run

started = time.perf_counter()
rows, t_in, t_out = [], 0, 0
for req in load("requests"):
    r = run(req["id"])
    exp = req["expected"]
    got = {l.code: l.quantity for l in r["priced"].lines}      # after transport was added in code
    checks = {
        "items": got == exp["items"],
        "express": r["express"] == exp["express"],
        "asks": ("must_ask" not in exp) or any(exp["must_ask"] in q.lower() for q in r["draft"].questions),
        "no money": not r["money_in_text"],
    }
    t_in, t_out = t_in + r["tokens_in"], t_out + r["tokens_out"]
    rows.append({"id": req["id"], "checks": checks, "expected": exp["items"], "got": got,
                 "total_eur": r["priced"].total, "retried": r["retried"], "questions": r["draft"].questions})
    print(f"{req['id']}  " + "  ".join(f"{k}: {'OK' if v else 'ZLE'}" for k, v in checks.items())
          + f"  | {r['priced'].total:>10.2f} € s DPH" + ("  (oprava kódu)" if r["retried"] else ""))
    if not checks["items"]:
        print(f"      čakané {exp['items']}\n      dostal  {got}")

n = len(rows)
for key in rows[0]["checks"]:
    print(f"{key}: {sum(r['checks'][key] for r in rows)}/{n}")
print(f"Všetko správne: {sum(all(r['checks'].values()) for r in rows)}/{n} | čas {time.perf_counter() - started:.0f} s "
      f"| tokeny {t_in}/{t_out}")
Path("results").mkdir(exist_ok=True)
Path("results/eval.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
