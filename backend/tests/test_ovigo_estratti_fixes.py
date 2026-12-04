# Retest of iteration_11 fixes: cron notifies after manual genera (notificatoAt), cron body handling, /pagato status codes, list/pdf regression
import os, time, uuid
import pytest, requests
from pymongo import MongoClient

BASE = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
SECRET = [l.split("=", 1)[1].strip() for l in open("/app/backend/.env") if l.startswith("WEBHOOK_CRON_SECRET=")][0]
db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))["ovigo"]
PREV = "2026-11"
MAIN = "es_2026-11_o_sud_o_sole"
RUN_IDS = []


def tok(e, p="Ovigo2026!"):
    r = requests.post(f"{BASE}/api/auth/login", json={"email": e, "password": p})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture(scope="module")
def H():
    return {"A": tok("admin@ovigo.it", "OvigoAdmin2026!"), "S": tok("stefania@viaggidelsole.demo"),
            "E": tok("elena@camminieborghi.demo"), "G": tok("gennaro@toursud.demo")}


def cron(run_id=None, **kw):
    rid = run_id or "TEST_" + uuid.uuid4().hex
    RUN_IDS.append(rid)
    return requests.post(f"{BASE}/api/cron/estratti", headers={"Authorization": "Bearer " + SECRET, "X-Webhook-Id": rid, **kw.pop("headers", {})}, **kw), rid


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    db.cron_runs.delete_many({"_id": {"$in": RUN_IDS}})
    db.estratti.update_one({"_id": MAIN, "stato": {"$ne": "da pagare"}}, {"$set": {"stato": "da pagare", "pagatoAt": None, "pagatoDa": None}})


# cron envelope handling
class TestCronBody:
    def test_no_auth_401(self):
        assert requests.post(f"{BASE}/api/cron/estratti").status_code == 401

    def test_empty_body_200(self):
        r, _ = cron()
        assert r.status_code == 200 and r.json() == {"ok": True}

    def test_invalid_json_400(self):
        r, _ = cron(data="not-json{", headers={"Content-Type": "application/json"})
        assert r.status_code == 400

    def test_duplicate_run_id(self):
        r1, rid = cron(json={})
        r2, _ = cron(run_id=rid, json={})
        assert r1.status_code == 200 and r2.json().get("duplicato") is True


# /pagato permission and state checks
class TestPagato:
    def test_unknown_id_404(self, H):
        assert requests.post(f"{BASE}/api/estratti/es_nope_x_y/pagato", headers=H["G"], json={}).status_code == 404

    def test_uninvolved_agency_404(self, H):
        assert requests.post(f"{BASE}/api/estratti/{MAIN}/pagato", headers=H["E"], json={}).status_code == 404

    def test_beneficiary_403(self, H):
        assert requests.post(f"{BASE}/api/estratti/{MAIN}/pagato", headers=H["S"], json={}).status_code == 403

    def test_annullato_400(self, H):
        sid = "es_2026-01_TEST_" + uuid.uuid4().hex[:6]
        db.estratti.insert_one({"_id": sid, "mese": "2026-01", "orgId": "o_sud", "rivenditoreOrgId": "o_sole", "stato": "annullato", "righe": [], "totale": 0})
        try:
            for who in ("A", "G"):
                r = requests.post(f"{BASE}/api/estratti/{sid}/pagato", headers=H[who], json={})
                assert r.status_code == 400, (who, r.status_code, r.text)
            assert db.estratti.find_one({"_id": sid})["stato"] == "annullato"
        finally:
            db.estratti.delete_one({"_id": sid})

    def test_payer_toggle(self, H):
        t0 = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        r = requests.post(f"{BASE}/api/estratti/{MAIN}/pagato", headers=H["G"], json={"pagato": True})
        assert r.status_code == 200 and db.estratti.find_one({"_id": MAIN})["stato"] == "pagato"
        r = requests.post(f"{BASE}/api/estratti/{MAIN}/pagato", headers=H["G"], json={"pagato": False})
        assert r.status_code == 200 and db.estratti.find_one({"_id": MAIN})["stato"] == "da pagare"
        db.notifications.delete_many({"estrattoId": MAIN, "createdAt": {"$gte": t0}})


# regression list/pdf
class TestRegression:
    @pytest.mark.parametrize("who,side", [("G", "orgId"), ("S", "rivenditoreOrgId")])
    def test_list_and_pdf(self, H, who, side):
        r = requests.get(f"{BASE}/api/estratti", headers=H[who])
        assert r.status_code == 200
        e = [x for x in r.json() if x["id"] == MAIN]
        assert e and e[0]["totale"] == 72.2 and e[0][side] in ("o_sud", "o_sole")
        p = requests.get(f"{BASE}/api/estratti/{MAIN}/pdf", headers=H[who])
        assert p.status_code == 200 and p.content[:4] == b"%PDF" and "attachment" in p.headers.get("content-disposition", "")


# main fix: manual genera first, then cron must notify both agencies once
class TestCronNotify:
    def test_manual_then_cron(self, H):
        idA = f"es_{PREV}_o_sole_o_cammini"
        assert not db.estratti.find_one({"_id": idA}), "pair already exists"
        cli = db.users.find_one({"ruolo": "cliente"})["_id"]
        tA, bA = "t_TEST_ecA" + uuid.uuid4().hex[:6], "bTESTecA" + uuid.uuid4().hex[:6]
        t0 = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        tour = {"titolo": "TEST_ cron tour", "tipo": "pullman", "dataInizio": "2027-03-10", "dataFine": "2027-03-10", "stato": "bozza",
                "commRivendita": 10, "commRivenditaTipo": "fisso", "orgId": "o_sole"}
        try:
            assert requests.put(f"{BASE}/api/doc/tours/{tA}", headers=H["S"], json=tour).status_code == 200
            bk = {"userId": cli, "tipo": "prenotazione", "stato": "bloccata", "pax": 2, "totale": 100, "createdAt": "2026-11-20T10:00:00.000Z",
                  "tourId": tA, "orgId": "o_sole", "rivenditoreOrgId": "o_cammini"}
            assert requests.put(f"{BASE}/api/doc/bookings/{bA}", headers=H["E"], json=bk).status_code == 200
            g = requests.post(f"{BASE}/api/estratti/genera", headers=H["E"], json={"mese": PREV})
            assert g.status_code == 200
            d = db.estratti.find_one({"_id": idA})
            assert d and d["totale"] == 20 and not d.get("notificatoAt")
            assert db.notifications.count_documents({"estrattoId": idA, "createdAt": {"$gte": t0}}) == 0
            main_before = db.estratti.find_one({"_id": MAIN})["notificatoAt"]
            r, _ = cron(json={})
            assert r.status_code == 200
            time.sleep(4)
            ns = list(db.notifications.find({"estrattoId": idA, "createdAt": {"$gte": t0}}))
            print("notifications after cron1:", [(n.get("to"), n.get("testo")) for n in ns])
            assert len(ns) == 2
            assert db.estratti.find_one({"_id": idA}).get("notificatoAt")
            assert db.notifications.count_documents({"estrattoId": MAIN, "createdAt": {"$gte": t0}}) == 0
            assert db.estratti.find_one({"_id": MAIN})["notificatoAt"] == main_before
            r, _ = cron(json={})
            assert r.status_code == 200 and not r.json().get("duplicato")
            time.sleep(4)
            assert db.notifications.count_documents({"estrattoId": idA, "createdAt": {"$gte": t0}}) == 2
        finally:
            requests.delete(f"{BASE}/api/doc/bookings/{bA}", headers=H["A"])
            requests.delete(f"{BASE}/api/doc/tours/{tA}", headers=H["A"])
            db.notifications.delete_many({"estrattoId": idA, "createdAt": {"$gte": t0}})
            db.estratti.delete_one({"_id": idA})
