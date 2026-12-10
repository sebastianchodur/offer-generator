"""
Checks the Slovak text written by the model before a customer sees it.

Code can find amounts, empty phrases, the most common missing accents and
terms that the template already states. It cannot judge style or every typo,
that stays with the salesperson.
"""

import re

MONEY = re.compile(r"\d[\d\s.,]*\s?(?:€|eur\b)", re.I)
PHRASES = re.compile(r"teš\w+ sa na|neváhajte|kľúčov\w*|veríme, že|vieme, že|sme presvedčen\w+|špičkov\w*|"
                     r"podklad\w*|najvyšš\w+ kvalit\w+|na mieru šit\w+|komplexn\w+ riešen\w+|spoľahliv\w+ partner\w*", re.I)
NO_ACCENTS = re.compile(r"\b(?:dakuj\w*|ďakujeme vam|prosim\w*|dobry|vas|vam|vasu|vasej|ponuku na mieru|potvrdte|uvedte|"
                        r"dalsi\w*|mozne|mozete|kedze|taktiez)\b", re.I)
TERMS = re.compile(r"\bexpres\w*|dodac\w+ (?:lehot|termín|dob)\w*|termín\w* dodania|\bdoprav(?:a|u|y|e|ou|né)\b|splatnos\w*|"
                   r"\bzáloh\w*|\btermín\w*|\btýžd(?:eň|ň\w+|ne)\b|podľa (?:\w+ )?kapacit\w*|do kedy", re.I)
POLITE = re.compile(r"(?<=[^\s.!?:]\s)V(?=(?:ás|ám|ami|áš|aš[aeiou]\w*|ášho|ášmu)\b)")


def tidy(text: str) -> str:
    """Mistakes with one possible correction: the model mixes 'Vám' and 'vám', writes 'dakujeme'
    (even after being told to correct it) and joins sentences with dashes."""
    text = re.sub(r"\bdakuj", "ďakuj", re.sub(r"\bDakuj", "Ďakuj", text.strip()))
    return POLITE.sub("v", re.sub(r" [–—] ", ", ", text))


def without_terms(points: list[str]) -> list[str]:
    """Drops points about transport, lead time or payment: the template states them from the calculated offer."""
    return [p for p in points if not TERMS.search(p)]


def text_problems(text: str, terms: bool = True) -> list[str]:
    """terms=False for the e-mail, which may state the lead time."""
    checks = [("suma v texte", MONEY), ("nevhodná fráza", PHRASES), ("chýba diakritika", NO_ACCENTS)]
    if terms:
        checks.append(("podmienky nepatria do textu", TERMS))
    return [f"{label}: „{m.group().strip()}“" for label, pattern in checks for m in pattern.finditer(text)]


def count(quantity: float, unit: str) -> str:
    """1 dodávka, 2 dodávky, 5 dodávok; units without plural forms here stay as they are."""
    number = f"{quantity:,.0f}".replace(",", " ") if float(quantity).is_integer() else f"{quantity:g}".replace(".", ",")
    forms = {"dodávka": ("dodávka", "dodávky", "dodávok"), "zákazka": ("zákazka", "zákazky", "zákaziek"),
             "ohyb": ("ohyb", "ohyby", "ohybov"), "týždeň": ("týždeň", "týždne", "týždňov")}.get(unit)
    if forms:
        unit = forms[0] if quantity == 1 else forms[1] if quantity in (2, 3, 4) else forms[2]
    return f"{number} {unit}"
