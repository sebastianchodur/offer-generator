"""
Retrieval over the company catalog (catalog/*.md) and the price list (prices.csv).

Every "## " section of a catalog file is one chunk, prefixed with the file's
title so it still makes sense on its own. The price list is turned into one
chunk per product group. Embeddings are computed locally with fastembed (the
same multilingual model as in policy-rag-assistant), so the catalog does not
leave the machine, and kept in memory: about 40 chunks need no database.

Run:  uv run rag.py "nerez do chemickej prevádzky"
"""

import csv
import re
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
ROOT = Path(__file__).parent
GROUP_TITLES = {"serial": "Cenník: sériové diely", "welded": "Cenník: rámy, podstavce a konštrukcie",
                "service": "Cenník: služby a povrchové úpravy", "transport": "Cenník: doprava"}


def load_prices() -> dict[str, dict]:
    with open(ROOT / "prices.csv", encoding="utf-8") as f:
        return {r["code"]: r | {"price_eur": float(r["price_eur"])} for r in csv.DictReader(f, delimiter=";")}


def chunks() -> list[dict]:
    out = []
    for path in sorted((ROOT / "catalog").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        parts = re.split(r"\n(?=## )", text)
        head = parts[0].strip()
        if len(parts) == 1 or len(head.splitlines()) > 1:   # file without sections or with an intro
            out.append({"source": path.name, "title": title, "text": head})
        for part in parts[1:]:
            out.append({"source": path.name, "title": title, "text": f"{title}\n{part.strip()}"})
    by_group: dict[str, list[str]] = {}
    for p in load_prices().values():
        by_group.setdefault(p["group"], []).append(
            f"{p['code']} {p['name']}: {p['price_eur']:.2f} € / {p['unit']}")
    for group, lines in by_group.items():
        out.append({"source": "prices.csv", "title": GROUP_TITLES[group],
                    "text": GROUP_TITLES[group] + " (bez DPH)\n" + "\n".join(lines)})
    return out


@lru_cache
def embedder():
    from fastembed import TextEmbedding
    return TextEmbedding(EMBED_MODEL)


@lru_cache
def index() -> tuple[list[dict], np.ndarray]:
    items = chunks()
    vectors = np.array(list(embedder().embed([c["text"] for c in items])))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    return items, vectors


def retrieve(query: str, k: int = 6) -> list[dict]:
    items, vectors = index()
    q = np.array(next(iter(embedder().embed([query]))))
    scores = vectors @ (q / np.linalg.norm(q))
    best = np.argsort(-scores)[:k]
    return [items[i] | {"score": float(scores[i])} for i in best]


if __name__ == "__main__":
    print(f"chunkov: {len(chunks())}")
    for c in retrieve(" ".join(sys.argv[1:]) or "konzoly pre vzduchotechniku"):
        print(f"{c['score']:.2f}  {c['source']:<22} {c['text'].splitlines()[1 if '\n' in c['text'] else 0][:70]}")
