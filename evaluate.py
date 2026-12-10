"""
Runs all requests in data/requests.json and compares the drafts with the
expected ones. Checks per request:

  items     the same price-list codes with the same quantities, transport included
  express   express delivery recognised (or not) correctly
  asks      what is missing or not offered is mentioned (must_ask patterns)
  text      no amounts, empty phrases, missing accents or terms in the model's text

Also writes every offer to offers/ and the results to results/eval.json.

Run:  uv run evaluate.py
"""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from offer import load, run
from rag import index


def check(expected: dict, r: dict) -> dict:
    mentioned = " ".join(r["draft"].questions + r["draft"].not_offered).lower()
    return {"items": {l.code: l.quantity for l in r["priced"].lines} == expected["items"],
            "express": r["express"] == expected["express"],
            "asks": all(re.search(pattern, mentioned) for pattern in expected.get("must_ask", [])),
            "text": not r["text_problems"]}


def main():
    requests = load("requests")
    index()                                                    # load the embedding model once, before the threads
    started = time.perf_counter()
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda q: run(q["id"]), requests))
    seconds = time.perf_counter() - started

    rows = []
    for req, r in zip(requests, results):
        checks, got = check(req["expected"], r), {l.code: l.quantity for l in r["priced"].lines}
        rows.append({"id": req["id"], "checks": checks, "expected": req["expected"]["items"], "got": got,
                     "total_eur": r["priced"].total, "corrected": r["first_problems"], "text_problems": r["text_problems"],
                     "questions": r["draft"].questions, "not_offered": r["draft"].not_offered})
        print(f"{req['id']:<4}" + "  ".join(f"{k}: {'OK' if v else 'ZLE'}" for k, v in checks.items())
              + f"  | {r['priced'].total:>10.2f} € s DPH" + (f"  (opravené: {'; '.join(r['first_problems'])})" if r["first_problems"] else ""))
        if not checks["items"]:
            print(f"      čakané {req['expected']['items']}\n      dostal  {got}")
        for p in r["text_problems"]:
            print(f"      {p}")

    n = len(rows)
    print(" | ".join(f"{key}: {sum(r['checks'][key] for r in rows)}/{n}" for key in rows[0]["checks"]))
    print(f"Všetko správne: {sum(all(r['checks'].values()) for r in rows)}/{n} | čas {seconds:.0f} s (4 naraz) "
          f"| tokeny {sum(r['tokens_in'] for r in results)}/{sum(r['tokens_out'] for r in results)}")
    Path("results").mkdir(exist_ok=True)
    Path("results/eval.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
