"""
Approval screen for the salesperson (Streamlit).

  1. Pick a qualified lead and paste the request (or use a sample request).
  2. Claude drafts the offer; the salesperson can change items, quantities,
     delivery, express and every text. Prices are recalculated in code on
     every change.
  3. The e-mail is built from the offer; the salesperson edits it, enters their name and
     approves. Only then are the PDF and the e-mail draft (.eml with the PDF
     attached) created. Nothing is sent.

Every approval is logged to results/approvals.jsonl with what the
salesperson changed against the AI draft.

Run:  uv run streamlit run app.py
"""

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from documents import full_body, render_html, to_eml, to_pdf, write_email
from offer import Item, discount, draft_offer, eur, lead_time, load, price_draft, standard_weeks
from rag import load_prices
from texts import count, text_problems

st.set_page_config(page_title="Cenové ponuky", layout="wide")
PRICES = load_prices()
CODES = [c for c in PRICES if not c.startswith("DOP-")]
DELIVERY = ["Slovensko", "Česko", "Rakúsko", "iná krajina", "osobný odber"]
OUT, LOG = Path("offers"), Path("results/approvals.jsonl")


def lines(text: str) -> list[str]:
    return [l.strip(" -•\t") for l in text.splitlines() if l.strip(" -•\t")]


def changes(ai, final, ai_express: bool, express: bool) -> list[str]:
    """What the salesperson changed against the AI draft, in words, for the approval log."""
    def totals(draft) -> dict[str, float]:
        out = {}
        for i in draft.items:
            out[i.code] = out.get(i.code, 0) + i.quantity
        return out

    a, b = totals(ai), totals(final)
    out = [f"{c}: pridané" if c not in a else f"{c}: odobraté" if c not in b else f"{c}: {a[c]:g} → {b[c]:g}"
           for c in sorted(a.keys() | b.keys()) if a.get(c) != b.get(c)]
    for field, label in [("delivery", "dodanie"), ("deliveries", "počet dodávok"), ("introduction", "úvod"),
                         ("technical_notes", "poznámky"), ("questions", "otázky"), ("not_offered", "čo neponúkame")]:
        if getattr(ai, field) != getattr(final, field):
            out.append(f"{label} upravené")
    if ai_express != express:
        out.append(f"expres {'pridaný' if express else 'zrušený'}")
    return out


st.title("Cenové ponuky")
st.caption("Modelová výroba s. r. o. je fiktívna firma. Claude navrhne ponuku z katalógu, cenu počíta kód podľa cenníka, "
           "obchodník návrh skontroluje a schváli. Aplikácia nič neodosiela.")

# 1. Request
st.subheader("1. Dopyt")
clients, requests = load("clients"), load("requests")
left, right = st.columns([2, 3])
sample = left.selectbox("Ukážkový dopyt", ["vlastný"] + [r["id"] for r in requests],
                        format_func=lambda r: "vlastný text" if r == "vlastný" else
                        f"{r}: {next(x['text'] for x in requests if x['id'] == r)[:60]}…")
req = next((r for r in requests if r["id"] == sample), None)
ids = [c["id"] for c in clients]
client = left.selectbox("Zákazník z výskumu leadov", clients, index=ids.index(req["client"]) if req else 0,
                        format_func=lambda c: f"{c['name']}, {c['country']}, priorita {c['priority']}",
                        key=f"client_{sample}")
text = right.text_area("Text dopytu", req["text"] if req else "", height=140, key=f"text_{sample}")

if left.button("Pripraviť návrh", type="primary", disabled=not text.strip()):
    with st.spinner("Hľadám v katalógu a pripravujem návrh…"):
        result = draft_offer({"id": sample, "client": client["id"], "text": text}, client)
    st.session_state.update(result=result, number=f"MV-{datetime.now():%y%m%d-%H%M%S}", email=None, email_for=None, approved=None)

result = st.session_state.get("result")
if not result:
    st.stop()
ai, number, customer = result["draft"], st.session_state["number"], result["customer"]

# 2. Review
st.subheader(f"2. Kontrola návrhu {number}")
st.write(f"Zákazník: **{customer['name']}**, {customer['country']}")
if customer["id"] != client["id"] or result["request"]["text"] != text:
    st.warning("Dopyt alebo zákazník hore sa zmenil. Návrh nižšie patrí k pôvodnému, pre nový kliknite na Pripraviť návrh.")
with st.expander("Ako model pochopil dopyt"):
    st.write(ai.understanding)
    st.caption(f"Zdroje z katalógu: {', '.join(result['sources'])}. Tokeny {result['tokens_in']} / {result['tokens_out']}.")

edit, preview = st.columns([1, 1], gap="large")
with edit:
    reasons = {i.code: i.reason for i in ai.items}
    edited = st.data_editor(
        pd.DataFrame([{"Kód": i.code, "Množstvo": i.quantity, "Z dopytu": i.reason} for i in ai.items],
                     columns=["Kód", "Množstvo", "Z dopytu"]),
        num_rows="dynamic", use_container_width=True, key=f"items_{number}",
        column_config={"Kód": st.column_config.SelectboxColumn(options=CODES, required=True, width="small"),
                       "Množstvo": st.column_config.NumberColumn(min_value=0.0, required=True, width="small"),
                       "Z dopytu": st.column_config.TextColumn(disabled=True)})
    c1, c2, c3 = st.columns(3)
    delivery = c1.selectbox("Dodanie", DELIVERY, index=DELIVERY.index(ai.delivery), key=f"del_{number}")
    deliveries = c2.number_input("Počet dodávok", 1, 20, max(1, ai.deliveries), key=f"dels_{number}")
    codes = [r["Kód"] for r in edited.to_dict("records") if r["Kód"]]
    express = c3.checkbox("Expres +15 %", value=result["express"], key=f"exp_{number}",
                          help=f"Termín v dopyte: {count(ai.requested_weeks, 'týždeň') if ai.requested_weeks is not None else 'neuvedený'}. "
                               f"Štandardná lehota týchto položiek: {count(standard_weeks(codes), 'týždeň')}.")
    intro = st.text_area("Úvod", ai.introduction, height=110, key=f"intro_{number}")
    notes = st.text_area("Poznámky k riešeniu, jeden bod na riadok", "\n".join(ai.technical_notes),
                         height=110, key=f"notes_{number}")
    questions = st.text_area("Otázky na zákazníka, jedna na riadok", "\n".join(ai.questions),
                             height=110, key=f"q_{number}")
    not_offered = st.text_area("Čo neponúkame, jedna vec na riadok", "\n".join(ai.not_offered),
                               height=80, key=f"no_{number}")

items = [Item(code=r["Kód"], quantity=float(r["Množstvo"]), reason=reasons.get(r["Kód"], "doplnil obchodník"))
         for r in edited.to_dict("records") if r["Kód"] and r["Množstvo"] and float(r["Množstvo"]) > 0]
final = ai.model_copy(update={"items": items, "delivery": delivery, "deliveries": int(deliveries),
                              "introduction": intro.strip(), "technical_notes": lines(notes),
                              "questions": lines(questions), "not_offered": lines(not_offered)})
priced = price_draft(final, express)
current = result | {"draft": final, "priced": priced, "express": express}
changed = changes(ai, final, result["express"], express)
version = final.model_dump_json() + str(express)          # the e-mail and the approval belong to one version of the offer

with preview:
    rows = [{"Položka": f"{l.code} {l.name[:20]}…" if len(l.name) > 20 else f"{l.code} {l.name}",
             "Množstvo": count(l.quantity, l.unit), "Zľava": discount(l.discount_pct),
             "Spolu": eur(l.total)} for l in priced.lines]
    if priced.express_fee:
        rows.append({"Položka": "Príplatok za expres 15 %", "Množstvo": "", "Zľava": "", "Spolu": eur(priced.express_fee)})
    if priced.handling_fee:
        rows.append({"Položka": "Manipulačný poplatok", "Množstvo": "", "Zľava": "", "Spolu": eur(priced.handling_fee)})
    if not items:
        st.info("Zatiaľ nie je čo naceniť. Doplňte položku a množstvo, alebo sa zákazníka opýtajte na to, čo chýba.")
    else:
        st.dataframe(pd.DataFrame(rows, columns=["Položka", "Množstvo", "Zľava", "Spolu"]), hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.TextColumn(width="small") for c in ["Množstvo", "Zľava", "Spolu"]})
        st.markdown(f"Spolu bez DPH **{eur(priced.subtotal)}**, s DPH **{eur(priced.total)}**  \n"
                    f"Dodacia lehota: {lead_time(priced, express)}")
    for n in priced.notes:
        st.caption(n)
    if found := text_problems(final.texts()):
        st.warning("Skontrolujte text: " + "; ".join(found))
    st.markdown("**Zmeny oproti návrhu AI**")
    st.write("\n".join(f"- {c}" for c in changed) if changed else "žiadne")

# 3. E-mail and approval
st.subheader("3. E-mail a schválenie")
if st.button("Napísať návrh e-mailu"):
    st.session_state.email = write_email(current, number)
    st.session_state.email_for = version
    for key in (f"subj_{number}", f"body_{number}"):      # show the new text, not the edited old one
        st.session_state.pop(key, None)
email = st.session_state.get("email")
subject = body = ""
outdated = bool(email) and st.session_state.email_for != version
if email:
    subject = st.text_input("Predmet", email.subject, key=f"subj_{number}")
    body = st.text_area("Text e-mailu", email.body, height=260, key=f"body_{number}")
    st.caption("Pod text sa doplní celková cena z ponuky a podpis." if items else
               "Bez položiek sa ponuka nedá schváliť. Text s otázkami môžete skopírovať a poslať zákazníkovi.")
    if outdated:
        st.warning("Ponuka sa po napísaní e-mailu zmenila. Napíšte e-mail znova, aby sedel s PDF.")
    if found := text_problems(f"{subject}\n{body}", terms=False):
        st.warning("Skontrolujte e-mail: " + "; ".join(found))
approver = st.text_input("Schvaľuje (meno obchodníka)", key=f"who_{number}")
ready = bool(email and not outdated and approver.strip() and items)
signed = (version, subject, body, approver.strip())
if st.button("Schváliť a vytvoriť PDF", type="primary", disabled=not ready):
    OUT.mkdir(exist_ok=True)
    LOG.parent.mkdir(exist_ok=True)
    with st.spinner("Vytváram PDF…"):
        pdf = to_pdf(render_html(current, number, approver.strip()), OUT / f"{number}.pdf")
        eml = to_eml(subject, full_body(body, current, approver.strip()), pdf, OUT / f"{number}.eml")
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"number": number, "approved_at": datetime.now().isoformat(timespec="seconds"),
                            "approved_by": approver.strip(), "client": customer["id"], "request": result["request"]["id"],
                            "total_without_vat": priced.subtotal, "changes": changed}, ensure_ascii=False) + "\n")
    st.session_state.approved = {"pdf": str(pdf), "eml": str(eml), "signed": signed}
if not ready:
    st.caption("Na schválenie treba aktuálny návrh e-mailu, meno obchodníka a aspoň jednu položku.")

approved = st.session_state.get("approved")
if approved and approved["signed"] != signed:
    st.warning("Po schválení ste ponuku alebo e-mail zmenili. Vytvorené súbory obsahujú pôvodnú verziu, schváľte ju znova.")
elif approved:
    st.success(f"Ponuka {number} je schválená. Súbory sú v priečinku offers/, nič sa neodoslalo.")
    d1, d2 = st.columns(2)
    d1.download_button("Stiahnuť PDF", Path(approved["pdf"]).read_bytes(), Path(approved["pdf"]).name, "application/pdf")
    d2.download_button("Stiahnuť e-mail (.eml)", Path(approved["eml"]).read_bytes(), Path(approved["eml"]).name,
                       "message/rfc822")
