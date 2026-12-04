# OVIGO estratti conto agenzie: list/get/genera/pdf/pagato permissions + commission calc + cron endpoint
import os
import time
import uuid
from datetime import datetime, timezone

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")
PW = "Ovigo2026!"
SOLE, SUD, CAM = "stefania@viaggidelsole.demo", "gennaro@toursud.demo", "elena@camminieborghi.demo"
CLIENT = "giulia.rossi@demo.it"
NOV_ID = "es_2026-11_o_sud_o_sole"
CRON_SECRET = [l.split("=", 1)[1].strip() for l in open("/app/backend/.env") if l.startswith("WEBHOOK_CRON_SECRET=")][0]
CUR = datetime.now(timezone.utc).strftime("%Y-%m")
CUR_ID = f"es_{CUR}_o_sole_o_sud"

_tok = {}


def login(email, pw=PW):
    if email not in _tok:
        r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)
        if r.status_code != 200:
            pytest.skip(f"login failed {email}")
        _tok[email] = r.json()
    return _tok[email]


def H(email, pw=PW):
    return {"Authorization": "Bearer " + login(email, pw)["token"]}


AH = lambda: H(*ADMIN)


# --- access control on list
class TestAccess:
    def test_anon_401(self):
        assert requests.get(f"{BASE_URL}/api/estratti", timeout=30).status_code == 401

    def test_client_403(self):
        assert requests.get(f"{BASE_URL}/api/estratti", headers=H(CLIENT), timeout=30).status_code == 403

    def test_bad_month_400(self):
        for m in ["2026-13", "abc", "2026-1"]:
            r = requests.get(f"{BASE_URL}/api/estratti", params={"mese": m}, headers=H(SUD), timeout=30)
            assert r.status_code == 400, m
        r = requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": "x"}, headers=H(SUD), timeout=30)
        assert r.status_code == 400

    def test_admin_sees_nov(self):
        r = requests.get(f"{BASE_URL}/api/estratti", params={"mese": "2026-11"}, headers=AH(), timeout=30)
        assert r.status_code == 200
        e = next(x for x in r.json() if x["id"] == NOV_ID)
        assert e["totale"] == 72.2 and e["pax"] == 2 and e["venduto"] == 722 and e["vendite"] == 1
        assert "righe" not in e and "_id" not in e

    @pytest.mark.parametrize("who", [SUD, SOLE])
    def test_both_agencies_see_nov(self, who):
        r = requests.get(f"{BASE_URL}/api/estratti", params={"mese": "2026-11"}, headers=H(who), timeout=30)
        assert r.status_code == 200
        assert any(x["id"] == NOV_ID for x in r.json())
        g = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=H(who), timeout=30)
        assert g.status_code == 200 and g.json()["righe"][0]["data"] == "08/11/2026"
        assert g.json()["righe"][0]["commissione"] == 72.2

    def test_unrelated_agency(self):
        r = requests.get(f"{BASE_URL}/api/estratti", params={"mese": "2026-11"}, headers=H(CAM), timeout=30)
        assert r.status_code == 200 and all(x["id"] != NOV_ID for x in r.json())
        assert requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=H(CAM), timeout=30).status_code == 404
        assert requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}/pdf", headers=H(CAM), timeout=30).status_code == 404
        assert requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}/pdf", headers=H(CLIENT), timeout=30).status_code == 403
        assert requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}/pdf", timeout=30).status_code == 401

    def test_unrelated_genera_does_not_touch(self):
        before = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=AH(), timeout=30).json()
        r = requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": "2026-11"}, headers=H(CAM), timeout=30)
        assert r.status_code == 200 and r.json()["estratti"] == 0
        after = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=AH(), timeout=30).json()
        assert after["aggiornatoAt"] == before["aggiornatoAt"] and after["stato"] == "da pagare"


# --- PDF
class TestPdf:
    @pytest.mark.parametrize("who", [SUD, SOLE, "admin"])
    def test_pdf(self, who):
        h = AH() if who == "admin" else H(who)
        r = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}/pdf", headers=h, timeout=60)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        assert "attachment" in r.headers.get("content-disposition", "") and ".pdf" in r.headers["content-disposition"]
        assert r.content[:4] == b"%PDF"
        import fitz
        txt = "".join(p.get_text() for p in fitz.open(stream=r.content, filetype="pdf"))
        for s in ["Tour Sud Italia", "Viaggi del Sole", "IT60X0542811101000000654321", "08/11/2026", "72,20", "722,00", "Commissione"]:
            assert s in txt, s


# --- pagato flow
class TestPagato:
    def test_beneficiary_and_unrelated_403(self):
        # beneficiary -> 403, unrelated agency -> 404 (statement not visible)
        for who, code in [(SOLE, 403), (CAM, 404)]:
            r = requests.post(f"{BASE_URL}/api/estratti/{NOV_ID}/pagato", json={"pagato": True}, headers=H(who), timeout=30)
            assert r.status_code == code, who

    def test_payer_marks_paid_then_reset(self):
        try:
            r = requests.post(f"{BASE_URL}/api/estratti/{NOV_ID}/pagato", json={"pagato": True}, headers=H(SUD), timeout=30)
            assert r.status_code == 200
            e = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=H(SOLE), timeout=30).json()
            assert e["stato"] == "pagato" and e["pagatoAt"]
            # paid: regenerate must not recompute
            g = requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": "2026-11"}, headers=AH(), timeout=30)
            assert g.status_code == 200
            e2 = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=AH(), timeout=30).json()
            assert e2["stato"] == "pagato" and e2["aggiornatoAt"] == e["aggiornatoAt"]
            # beneficiary notification
            s = requests.get(f"{BASE_URL}/api/sync", headers=H(SOLE), timeout=60).json()
            notes = [n for n in s["docs"].get("notifications", []) if (n.get("data") or {}).get("estrattoId") == NOV_ID or NOV_ID in str(n)]
            assert any("pagate" in str(n) for n in notes), "no beneficiary notification"
        finally:
            r = requests.post(f"{BASE_URL}/api/estratti/{NOV_ID}/pagato", json={"pagato": False}, headers=H(SUD), timeout=30)
            assert r.status_code == 200
            e = requests.get(f"{BASE_URL}/api/estratti/{NOV_ID}", headers=AH(), timeout=30).json()
            assert e["stato"] == "da pagare" and not e.get("pagatoAt")


# --- commission calc end-to-end via API (current month)
class TestCalc:
    def test_calc_fisso_perc_annul(self):
        tid = "t_TEST_es" + uuid.uuid4().hex[:8]
        b1, b2 = "bTEST" + uuid.uuid4().hex[:8], "bTEST" + uuid.uuid4().hex[:8]
        cli = login(CLIENT)["user"]["id"]
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            t = requests.put(f"{BASE_URL}/api/doc/tours/{tid}", headers=H(SOLE), timeout=30, json={
                "orgId": "o_sole", "titolo": "TEST_ estratto tour", "tipo": "pullman", "dataInizio": "2027-03-10", "dataFine": "2027-03-10",
                "stato": "bozza", "rivendibile": True, "commRivendita": 15, "commRivenditaTipo": "fisso", "quota": {"netto": 80, "markup": 25}})
            assert t.status_code == 200, t.text
            base = {"tourId": tid, "orgId": "o_sole", "userId": cli, "tipo": "prenotazione", "stato": "bloccata", "rivenditoreOrgId": "o_sud",
                    "pagato": 0, "createdAt": now}
            r1 = requests.put(f"{BASE_URL}/api/doc/bookings/{b1}", headers=H(SUD), timeout=30, json={**base, "pax": 3, "totale": 300})
            assert r1.status_code == 200, r1.text
            r2 = requests.put(f"{BASE_URL}/api/doc/bookings/{b2}", headers=H(SUD), timeout=30,
                              json={**base, "pax": 2, "totale": 200, "commRivendita": 10, "commRivenditaTipo": "perc"})
            assert r2.status_code == 200, r2.text
            g = requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": CUR}, headers=H(SUD), timeout=30)
            assert g.status_code == 200 and g.json()["estratti"] >= 1
            e = requests.get(f"{BASE_URL}/api/estratti/{CUR_ID}", headers=H(SOLE), timeout=30).json()
            assert e["orgId"] == "o_sole" and e["rivenditoreOrgId"] == "o_sud"
            assert e["totale"] == 65 and e["pax"] == 5 and e["vendite"] == 2 and e["venduto"] == 500
            regs = sorted(r["regola"] for r in e["righe"])
            assert any("a persona" in x for x in regs) and any("%" in x for x in regs)
            # annul booking 2 -> only 45
            r2b = requests.put(f"{BASE_URL}/api/doc/bookings/{b2}", headers=H(SUD), timeout=30,
                               json={**base, "pax": 2, "totale": 200, "commRivendita": 10, "commRivenditaTipo": "perc", "stato": "annullata"})
            assert r2b.status_code == 200
            requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": CUR}, headers=H(SOLE), timeout=30)
            e = requests.get(f"{BASE_URL}/api/estratti/{CUR_ID}", headers=H(SUD), timeout=30).json()
            assert e["totale"] == 45 and e["vendite"] == 1
        finally:
            for c, i in [("bookings", b1), ("bookings", b2), ("tours", tid)]:
                requests.delete(f"{BASE_URL}/api/doc/{c}/{i}", headers=AH(), timeout=30)
        # sales gone -> annullato and hidden
        requests.post(f"{BASE_URL}/api/estratti/genera", json={"mese": CUR}, headers=AH(), timeout=30)
        e = requests.get(f"{BASE_URL}/api/estratti/{CUR_ID}", headers=AH(), timeout=30).json()
        assert e["stato"] == "annullato" and e["totale"] == 0
        lst = requests.get(f"{BASE_URL}/api/estratti", params={"mese": CUR}, headers=AH(), timeout=30).json()
        assert all(x["id"] != CUR_ID for x in lst)


# --- cron endpoint
class TestCron:
    def test_no_auth_401(self):
        assert requests.post(f"{BASE_URL}/api/cron/estratti", json={}, timeout=30).status_code == 401
        r = requests.post(f"{BASE_URL}/api/cron/estratti", json={}, headers={"Authorization": "Bearer wrong"}, timeout=30)
        assert r.status_code == 401

    def test_ok_and_duplicate(self):
        rid = "TEST_run_" + uuid.uuid4().hex
        h = {"Authorization": "Bearer " + CRON_SECRET, "X-Webhook-Id": rid}
        t0 = time.time()
        r = requests.post(f"{BASE_URL}/api/cron/estratti", json={"run_id": rid}, headers=h, timeout=30)
        assert r.status_code == 200 and r.json().get("ok") and not r.json().get("duplicato")
        assert time.time() - t0 < 10
        r2 = requests.post(f"{BASE_URL}/api/cron/estratti", json={"run_id": rid}, headers=h, timeout=30)
        assert r2.status_code == 200 and r2.json().get("duplicato") is True

    def test_empty_body_acks(self):
        # cron platforms may POST with no body; should still ack 2xx
        h = {"Authorization": "Bearer " + CRON_SECRET, "X-Webhook-Id": "TEST_run_" + uuid.uuid4().hex}
        r = requests.post(f"{BASE_URL}/api/cron/estratti", headers=h, timeout=30)
        assert r.status_code in (200, 202), r.status_code
