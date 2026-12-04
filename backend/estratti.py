"""Estratti conto mensili delle commissioni dovute alle agenzie che rivendono i viaggi."""
import io
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def eur(n) -> str:
    s = f"{round(num(n), 2):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "€ " + s


def gma(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else (iso or "")


def mese_label(mese: str) -> str:
    y, m = mese.split("-")
    return f"{MESI[int(m) - 1]} {y}"


def mese_precedente(now: datetime = None) -> str:
    now = now or datetime.now(timezone.utc)
    y, m = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    return f"{y:04d}-{m:02d}"


def regola(b: dict, t: dict) -> tuple:
    if b.get("commRivendita") not in (None, ""):
        return num(b["commRivendita"]), "fisso" if b.get("commRivenditaTipo") == "fisso" else "perc"
    return num(t.get("commRivendita")), "fisso" if t.get("commRivenditaTipo") == "fisso" else "perc"


def regola_txt(v: float, tipo: str) -> str:
    return f"{eur(v)} a persona" if tipo == "fisso" else f"{v:g}% sul prezzo"


def importo(v: float, tipo: str, b: dict) -> float:
    return round(v * num(b.get("pax")) if tipo == "fisso" else num(b.get("totale")) * v / 100, 2)


async def calcola(db, mese: str, org_id: str = None) -> dict:
    """Raggruppa per (agenzia che paga, agenzia che ha venduto) le vendite del mese."""
    q = {"tipo": "prenotazione", "rivenditoreOrgId": {"$nin": [None, ""]}, "stato": {"$ne": "annullata"}, "createdAt": {"$regex": "^" + mese}}
    if org_id:
        q["$or"] = [{"orgId": org_id}, {"rivenditoreOrgId": org_id}]
    tours, users, gruppi = {}, {}, {}
    async for b in db.bookings.find(q).sort("createdAt", 1):
        tid = b.get("tourId")
        if tid not in tours:
            tours[tid] = await db.tours.find_one({"_id": tid}) or {}
        t = tours[tid]
        uid = b.get("userId")
        if uid and uid not in users:
            users[uid] = await db.users.find_one({"_id": uid}, {"nome": 1, "cognome": 1}) or {}
        u = users.get(uid) or {}
        v, tipo = regola(b, t)
        key = (b.get("orgId"), b["rivenditoreOrgId"])
        gruppi.setdefault(key, []).append({
            "bookingId": b["_id"], "data": gma(b.get("createdAt") or ""), "tour": t.get("titolo", ""), "partenza": gma(t.get("dataInizio", "")),
            "cliente": f"{u.get('nome', '')} {u.get('cognome', '')}".strip(), "pax": int(num(b.get("pax"))), "totale": round(num(b.get("totale")), 2),
            "regola": regola_txt(v, tipo), "commissione": importo(v, tipo, b),
        })
    return gruppi


async def genera(db, mese: str, org_id: str = None, notify=None, iso_now=None) -> list:
    out = []
    for (pagante, venditore), righe in (await calcola(db, mese, org_id)).items():
        sid = f"es_{mese}_{pagante}_{venditore}"
        old = await db.estratti.find_one({"_id": sid})
        if old and old.get("stato") == "pagato":
            out.append(sid)
            continue
        doc = {"_id": sid, "mese": mese, "orgId": pagante, "rivenditoreOrgId": venditore, "righe": righe,
               "vendite": len(righe), "pax": sum(r["pax"] for r in righe), "venduto": round(sum(r["totale"] for r in righe), 2),
               "totale": round(sum(r["commissione"] for r in righe), 2), "stato": "da pagare",
               "createdAt": (old or {}).get("createdAt") or iso_now(), "aggiornatoAt": iso_now(), "notificatoAt": (old or {}).get("notificatoAt")}
        await db.estratti.replace_one({"_id": sid}, doc, upsert=True)
        if notify and not doc["notificatoAt"] and await db.estratti.find_one_and_update({"_id": sid, "notificatoAt": None}, {"$set": {"notificatoAt": iso_now()}}):
            ven = await db.orgs.find_one({"_id": venditore}) or {}
            pag = await db.orgs.find_one({"_id": pagante}) or {}
            await notify("org:" + pagante, f"🧾 Estratto conto di {mese_label(mese)}: devi {eur(doc['totale'])} di commissioni a {ven.get('nome', '')}.", {"estrattoId": sid})
            await notify("org:" + venditore, f"🧾 Estratto conto di {mese_label(mese)}: {pag.get('nome', '')} ti deve {eur(doc['totale'])} di commissioni.", {"estrattoId": sid})
        out.append(sid)
    # estratti non pagati rimasti senza vendite (es. prenotazioni annullate): annullati, non cancellati
    q = {"mese": mese, "stato": "da pagare", "_id": {"$nin": out}}
    if org_id:
        q["$or"] = [{"orgId": org_id}, {"rivenditoreOrgId": org_id}]
    await db.estratti.update_many(q, {"$set": {"stato": "annullato", "righe": [], "vendite": 0, "pax": 0, "venduto": 0, "totale": 0, "aggiornatoAt": iso_now()}})
    return out


def _org_block(o: dict, ruolo: str, st) -> Paragraph:
    banca = o.get("banca") or {}
    righe = [f"<b>{ruolo}</b>", f"<b>{o.get('nome', '')}</b>"]
    if o.get("indirizzo") or o.get("citta"):
        righe.append(f"{o.get('indirizzo', '')} {o.get('citta', '')}".strip())
    if o.get("piva"):
        righe.append(f"P.IVA {o['piva']}")
    if o.get("pec") or o.get("email"):
        righe.append(o.get("pec") or o.get("email"))
    if ruolo.startswith("Beneficiario") and banca.get("iban"):
        righe.append(f"IBAN {banca['iban']}" + (f" · {banca.get('intestatario')}" if banca.get("intestatario") else ""))
    return Paragraph("<br/>".join(righe), st)


def pdf(e: dict, pagante: dict, venditore: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Estratto conto {mese_label(e['mese'])}", author="OVIGO")
    ss = getSampleStyleSheet()
    ink, coral, soft = colors.HexColor("#16302f"), colors.HexColor("#e2622b"), colors.HexColor("#f3efe6")
    h = ParagraphStyle("h", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=20, textColor=ink, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("s", parent=ss["Normal"], fontSize=9.5, textColor=colors.HexColor("#4a5e5c"))
    small = ParagraphStyle("sm", parent=ss["Normal"], fontSize=8.5, leading=11, textColor=ink)
    cell = ParagraphStyle("c", parent=small, fontSize=8, leading=10)
    stato = "PAGATO" + (f" il {gma(e['pagatoAt'])}" if e.get("pagatoAt") else "") if e.get("stato") == "pagato" else "DA PAGARE"
    els = [
        Paragraph('<font color="#16302f">OVI</font><font color="#e2622b">GO</font>', ParagraphStyle("logo", parent=h, fontSize=16)),
        Spacer(1, 4),
        Paragraph(f"Estratto conto commissioni · {mese_label(e['mese']).capitalize()}", h),
        Paragraph(f"N. {e['_id']} · generato il {gma(e.get('aggiornatoAt') or '')} · stato: <b>{stato}</b>", sub),
        Spacer(1, 10),
    ]
    parti = Table([[_org_block(pagante, "Agenzia organizzatrice (paga)", small), _org_block(venditore, "Beneficiario · agenzia che ha venduto", small)]],
                  colWidths=[89 * mm, 89 * mm])
    parti.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), soft), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#e3ddd0")), ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e3ddd0")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    els += [parti, Spacer(1, 12)]
    data = [["Data", "Viaggio", "Cliente", "Pax", "Venduto", "Regola", "Commissione"]]
    for r in e["righe"]:
        tour = r["tour"] + (f"<br/><font color='#6b7c7a'>partenza {r['partenza']}</font>" if r.get("partenza") else "")
        data.append([r["data"], Paragraph(tour, cell), Paragraph(r.get("cliente") or "—", cell), str(r["pax"]), eur(r["totale"]),
                     Paragraph(r["regola"], cell), eur(r["commissione"])])
    data.append(["", Paragraph(f"<b>Totale · {e['vendite']} {'vendita' if e['vendite'] == 1 else 'vendite'}</b>", cell), "", str(e["pax"]), eur(e["venduto"]), "", eur(e["totale"])])
    tb = Table(data, colWidths=[19 * mm, 50 * mm, 30 * mm, 10 * mm, 22 * mm, 25 * mm, 22 * mm], repeatRows=1)
    tb.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
        ("BACKGROUND", (0, 0), (-1, 0), ink), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (3, 0), (4, -1), "RIGHT"), ("ALIGN", (6, 0), (6, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#faf8f3")]),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#e3ddd0")),
        ("BACKGROUND", (0, -1), (-1, -1), soft), ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8.5), ("TEXTCOLOR", (6, -1), (6, -1), coral),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    els += [tb, Spacer(1, 14)]
    banca = (venditore.get("banca") or {})
    pag = f"Importo da pagare: <b>{eur(e['totale'])}</b>"
    if banca.get("iban"):
        pag += f" con bonifico su IBAN <b>{banca['iban']}</b>" + (f" intestato a {banca.get('intestatario')}" if banca.get("intestatario") else "")
    pag += f", causale «Commissioni {mese_label(e['mese'])} {e['_id'][-12:]}»."
    els += [Paragraph(pag, small), Spacer(1, 6),
            Paragraph("Le commissioni sono calcolate su ogni vendita registrata nel mese (esclusi gli annullamenti) con la regola concordata al momento della vendita: "
                      "% sul prezzo pagato dal cliente oppure importo fisso per partecipante. Documento riepilogativo, non costituisce fattura.", sub)]
    doc.build(els)
    return buf.getvalue()
