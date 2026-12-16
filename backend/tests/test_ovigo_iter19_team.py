# OVIGO iter19: agency team management (/api/org/membri) - collaboratori + accompagnatori with temp passwords
import os
import uuid
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
STEF = ("stefania@viaggidelsole.demo", "Ovigo2026!")
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")
GIULIA = ("giulia.rossi@demo.it", "Ovigo2026!")
GENNARO = ("gennaro@toursud.demo", "Ovigo2026!")
CREATED = []
S = uuid.uuid4().hex[:6]
ST = {}


def login(email, pw):
    return requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)


def H(t):
    return {"Authorization": f"Bearer {t}"}


def tok(cred):
    r = login(*cred)
    assert r.status_code == 200, r.text
    return H(r.json()["token"])


@pytest.fixture(scope="module")
def stef():
    return tok(STEF)


@pytest.fixture(scope="module")
def admin():
    return tok(ADMIN)


@pytest.fixture(scope="module", autouse=True)
def cleanup(stef):
    yield
    h = tok(STEF)
    for uid in CREATED:
        requests.post(f"{BASE_URL}/api/org/membri/{uid}/disattiva", json={"disattivato": True}, headers=h, timeout=30)


# --- list / auth gating
class TestList:
    def test_anon_401(self):
        assert requests.get(f"{BASE_URL}/api/org/membri", timeout=30).status_code == 401

    def test_client_403(self):
        assert requests.get(f"{BASE_URL}/api/org/membri", headers=tok(GIULIA), timeout=30).status_code == 403

    def test_accompagnatore_403(self):
        assert requests.get(f"{BASE_URL}/api/org/membri", headers=tok(("luca.neri@staff.demo", "Ovigo2026!")), timeout=30).status_code == 403

    def test_manager_list(self, stef):
        r = requests.get(f"{BASE_URL}/api/org/membri", headers=stef, timeout=30)
        assert r.status_code == 200
        l = r.json()
        ids = {x["id"] for x in l}
        assert "u_acc1" in ids
        for x in l:
            assert x["stato"] in ("attivo", "temp", "temp_scaduta", "invito", "nessun_accesso")
            assert "tempExp" in x and "lastLogin" in x

    def test_admin_needs_orgid(self, admin):
        assert requests.get(f"{BASE_URL}/api/org/membri", headers=admin, timeout=30).status_code == 400
        r = requests.get(f"{BASE_URL}/api/org/membri?orgId=o_sole", headers=admin, timeout=30)
        assert r.status_code == 200 and any(x["id"] == "u_acc1" for x in r.json())


# --- creation & validation
class TestCreate:
    def test_validation(self, stef):
        u = f"{BASE_URL}/api/org/membri"
        assert requests.post(u, json={"tipo": "collaboratore", "nome": "TEST", "email": f"test_x{S}@example.com"}, headers=stef, timeout=30).status_code == 400
        assert requests.post(u, json={"tipo": "boss", "nome": "TEST", "cognome": "X", "email": f"test_x{S}@example.com"}, headers=stef, timeout=30).status_code == 400
        assert requests.post(u, json={"tipo": "collaboratore", "nome": "TEST", "cognome": "X", "email": "luca.neri@staff.demo"}, headers=stef, timeout=30).status_code == 409
        assert requests.post(u, json={"tipo": "collaboratore", "nome": "TEST", "cognome": "X", "email": f"test_x{S}@example.com", "passwordTemp": "abc"}, headers=stef, timeout=30).status_code == 400
        assert requests.post(u, json={"tipo": "collaboratore", "nome": "TEST", "cognome": "X", "email": f"test_x{S}@example.com", "passwordTemp": "abcdefghij"}, headers=stef, timeout=30).status_code == 400

    def test_create_collab_temp(self, stef):
        b = {"tipo": "collaboratore", "nome": "TEST_Coll", "cognome": S, "email": f"test_coll_{S}@example.com", "telefono": "+390000",
             "passwordTemp": "Collab1234", "mansione": "Booking", "permessi": {"crea": True, "prezzi": False, "pagamenti": False}}
        r = requests.post(f"{BASE_URL}/api/org/membri", json=b, headers=stef, timeout=30)
        assert r.status_code == 200, r.text
        j = r.json()
        CREATED.append(j["id"]); ST["coll"] = j["id"]
        assert j["passwordTemp"] is True and j["link"] is None and j["scade"]
        from datetime import datetime, timezone
        hrs = (datetime.fromisoformat(j["scade"]) - datetime.now(timezone.utc)).total_seconds() / 3600
        assert 35.5 < hrs <= 36.1
        st = {x["id"]: x for x in requests.get(f"{BASE_URL}/api/org/membri", headers=stef, timeout=30).json()}
        assert st[j["id"]]["stato"] == "temp"

    def test_create_acc_link(self, stef):
        b = {"tipo": "accompagnatore", "nome": "TEST_Acc", "cognome": S, "email": f"test_acc_{S}@example.com", "compenso": 120, "lingue": "inglese"}
        r = requests.post(f"{BASE_URL}/api/org/membri", json=b, headers=stef, timeout=30)
        assert r.status_code == 200, r.text
        j = r.json()
        CREATED.append(j["id"]); ST["acc"] = j["id"]
        assert j["passwordTemp"] is False and "#reset-" in j["link"]
        st = {x["id"]: x for x in requests.get(f"{BASE_URL}/api/org/membri", headers=stef, timeout=30).json()}
        assert st[j["id"]]["stato"] == "invito"

    def test_admin_create_with_orgid(self, admin):
        b = {"orgId": "o_sole", "tipo": "accompagnatore", "nome": "TEST_AdmAcc", "cognome": S, "email": f"test_admacc_{S}@example.com", "passwordTemp": "Accomp1234"}
        r = requests.post(f"{BASE_URL}/api/org/membri", json=b, headers=admin, timeout=30)
        assert r.status_code == 200, r.text
        CREATED.append(r.json()["id"]); ST["admacc"] = r.json()["id"]


# --- collaborator login with temp pw, forced change, then restricted
class TestCollabFlow:
    def test_collab_login_forced_change(self):
        r = login(f"test_coll_{S}@example.com", "Collab1234")
        assert r.status_code == 200 and r.json()["mustChange"] is True
        u = r.json()["user"]
        assert u["ruolo"] == "organizzatore" and u["orgId"] == "o_sole" and u["permessi"] == {"crea": True, "prezzi": False, "pagamenti": False}
        h = H(r.json()["token"])
        assert requests.get(f"{BASE_URL}/api/org/membri", headers=h, timeout=30).status_code == 403
        r2 = requests.post(f"{BASE_URL}/api/auth/password", json={"new": "CollabNew99"}, headers=h, timeout=30)
        assert r2.status_code == 200
        ST["coll_h"] = H(r2.json()["token"])

    def test_collab_cannot_manage_team(self):
        h = ST["coll_h"]
        assert requests.get(f"{BASE_URL}/api/org/membri", headers=h, timeout=30).status_code == 403
        assert requests.post(f"{BASE_URL}/api/org/membri", json={"tipo": "collaboratore", "nome": "TEST", "cognome": "Y", "email": f"test_y{S}@example.com"}, headers=h, timeout=30).status_code == 403
        assert requests.post(f"{BASE_URL}/api/org/membri/{ST['acc']}/disattiva", json={"disattivato": True}, headers=h, timeout=30).status_code == 403

    def test_collab_sync_works(self):
        r = requests.get(f"{BASE_URL}/api/sync", headers=ST["coll_h"], timeout=30)
        assert r.status_code == 200
        assert r.json().get("me") == ST["coll"]

    def test_collab_cannot_escalate_other_member_permessi(self):
        """A collaborator should NOT be able to edit another team member's permessi via the generic doc API."""
        sync = requests.get(f"{BASE_URL}/api/sync", headers=ST["coll_h"], timeout=30).json()
        users = {u["id"]: u for u in sync["docs"].get("users", [])}
        acc = users.get(ST["acc"])
        assert acc, "collab sees accompagnatore in sync"
        mod = dict(acc); mod["ruolo"] = "organizzatore"; mod.pop("permessi", None)
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['acc']}", json=mod, headers=ST["coll_h"], timeout=30)
        # revert if accepted
        if r.status_code == 200:
            requests.put(f"{BASE_URL}/api/doc/users/{ST['acc']}", json=acc, headers=tok(STEF), timeout=30)
        assert r.status_code == 403, f"collaborator changed another member into full-access organizzatore: {r.status_code} {r.text[:200]}"


# --- accesso + disattiva
class TestAccessAndDisable:
    def test_access_new_temp_closes_sessions(self, stef):
        old = ST["coll_h"]
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['coll']}/accesso", json={"passwordTemp": "Reset5678"}, headers=stef, timeout=30)
        assert r.status_code == 200 and r.json()["passwordTemp"] is True
        assert requests.get(f"{BASE_URL}/api/auth/me", headers=old, timeout=30).status_code == 401
        assert login(f"test_coll_{S}@example.com", "CollabNew99").status_code == 401
        l = login(f"test_coll_{S}@example.com", "Reset5678")
        assert l.status_code == 200 and l.json()["mustChange"] is True

    def test_access_link(self, stef):
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['acc']}/accesso", json={}, headers=stef, timeout=30)
        assert r.status_code == 200 and "#reset-" in r.json()["link"]
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['acc']}/accesso", headers=stef, timeout=30)
        assert r.status_code == 200

    def test_access_weak_pw(self, stef):
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['coll']}/accesso", json={"passwordTemp": "short"}, headers=stef, timeout=30)
        assert r.status_code == 400

    def test_access_other_agency_404(self, stef):
        assert requests.post(f"{BASE_URL}/api/org/membri/u_acc2/accesso", json={}, headers=stef, timeout=30).status_code == 404
        assert requests.post(f"{BASE_URL}/api/org/membri/u_org2/disattiva", json={"disattivato": False}, headers=stef, timeout=30).status_code == 404
        assert requests.post(f"{BASE_URL}/api/org/membri/u_cli_nonexist/accesso", json={}, headers=stef, timeout=30).status_code == 404

    def test_access_self_400(self, stef):
        # link-only (no password change) on self: harmless; spec expects 400
        r = requests.post(f"{BASE_URL}/api/org/membri/u_org1/accesso", json={}, headers=stef, timeout=30)
        assert r.status_code == 400, f"self-access not blocked for seed titolare (no titolare flag): {r.status_code}"

    def test_disable_reenable(self, stef):
        l = login(f"test_admacc_{S}@example.com", "Accomp1234")
        assert l.status_code == 200
        h = H(l.json()["token"])
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['admacc']}/disattiva", json={"disattivato": True}, headers=stef, timeout=30)
        assert r.status_code == 200
        assert requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30).status_code == 401
        assert login(f"test_admacc_{S}@example.com", "Accomp1234").status_code == 401
        r = requests.post(f"{BASE_URL}/api/org/membri/{ST['admacc']}/disattiva", json={"disattivato": False}, headers=stef, timeout=30)
        assert r.status_code == 200
        assert login(f"test_admacc_{S}@example.com", "Accomp1234").status_code == 200


# --- accompagnatore temp login -> change -> accompagnatore role
class TestAccompagnatore:
    def test_acc_flow(self):
        l = login(f"test_admacc_{S}@example.com", "Accomp1234")
        assert l.status_code == 200 and l.json()["mustChange"] is True
        h = H(l.json()["token"])
        assert requests.get(f"{BASE_URL}/api/sync", headers=h, timeout=30).status_code in (200, 403)
        r = requests.post(f"{BASE_URL}/api/auth/password", json={"new": "AccNew9999"}, headers=h, timeout=30)
        assert r.status_code == 200
        me = requests.get(f"{BASE_URL}/api/auth/me", headers=H(r.json()["token"]), timeout=30).json()
        assert me["user"]["ruolo"] == "accompagnatore" and me["user"]["orgId"] == "o_sole" and me["mustChange"] is False
        st = {x["id"]: x for x in requests.get(f"{BASE_URL}/api/org/membri", headers=tok(STEF), timeout=30).json()}
        assert st[ST["admacc"]]["stato"] == "attivo" and st[ST["admacc"]]["lastLogin"]


# --- regression: demo logins
class TestRegression:
    @pytest.mark.parametrize("cred", [STEF, GIULIA, ADMIN, ("luca.neri@staff.demo", "Ovigo2026!"), ("admin@ovigo.demo", "Ovigo2026!")])
    def test_demo_login(self, cred):
        r = login(*cred)
        assert r.status_code == 200 and r.json()["mustChange"] is False

    def test_admin_orgs(self, admin):
        r = requests.get(f"{BASE_URL}/api/sync", headers=admin, timeout=30)
        assert r.status_code == 200 and len(r.json()["docs"].get("orgs", [])) >= 3
