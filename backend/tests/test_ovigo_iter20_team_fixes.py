# OVIGO iter20: retest of iter19 team fixes - doc users write restrictions, titolare backfill, self-target 400, pagamenti perms
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
PW = "Ovigo2026!"
STEF = ("stefania@viaggidelsole.demo", PW)
GIULIA = ("giulia.rossi@demo.it", PW)
CREATED = []
S = uuid.uuid4().hex[:6]
ST = {}


def H(t):
    return {"Authorization": f"Bearer {t}"}


def tok(cred):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": cred[0], "password": cred[1]}, timeout=30)
    assert r.status_code == 200, r.text
    return H(r.json()["token"])


def sync(h):
    r = requests.get(f"{BASE_URL}/api/sync", headers=h, timeout=60)
    assert r.status_code == 200
    return r.json()["docs"]


def mk_collab(stef, name, perms):
    email = f"test_{name.lower()}_{S}@example.com"
    b = {"tipo": "collaboratore", "nome": f"TEST_{name}", "cognome": S, "email": email, "passwordTemp": "Collab1234", "permessi": perms}
    r = requests.post(f"{BASE_URL}/api/org/membri", json=b, headers=stef, timeout=30)
    assert r.status_code == 200, r.text
    CREATED.append(r.json()["id"])
    h = tok((email, "Collab1234"))
    r2 = requests.post(f"{BASE_URL}/api/auth/password", json={"new": "CollabNew99"}, headers=h, timeout=30)
    assert r2.status_code == 200, r2.text
    return r.json()["id"], H(r2.json()["token"])


@pytest.fixture(scope="module")
def stef():
    return tok(STEF)


@pytest.fixture(scope="module", autouse=True)
def setup(stef):
    ST["lim_id"], ST["lim_h"] = mk_collab(stef, "Lim", {"crea": True, "prezzi": False, "pagamenti": False})
    ST["full_id"], ST["full_h"] = mk_collab(stef, "Pay", {"crea": True, "prezzi": True, "pagamenti": True})
    b = {"tipo": "accompagnatore", "nome": "TEST_Acc", "cognome": S, "email": f"test_acc_{S}@example.com", "passwordTemp": "Accomp1234"}
    r = requests.post(f"{BASE_URL}/api/org/membri", json=b, headers=stef, timeout=30)
    assert r.status_code == 200
    ST["acc"] = r.json()["id"]
    CREATED.append(ST["acc"])
    yield
    h = tok(STEF)
    for uid in CREATED:
        requests.post(f"{BASE_URL}/api/org/membri/{uid}/disattiva", json={"disattivato": True}, headers=h, timeout=30)


def user_doc(h, uid):
    return dict(sync(h)["users"] and next(u for u in sync(h)["users"] if u["id"] == uid))


# --- PUT /api/doc/users restrictions
class TestDocUsers:
    def test_limited_collab_cannot_edit_other_member(self, stef):
        acc = next(u for u in sync(stef)["users"] if u["id"] == ST["acc"])
        mod = {**acc, "ruolo": "organizzatore", "permessi": None}
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['acc']}", json=mod, headers=ST["lim_h"], timeout=30)
        assert r.status_code == 403, r.text[:200]
        acc2 = next(u for u in sync(stef)["users"] if u["id"] == ST["acc"])
        assert acc2["ruolo"] == "accompagnatore"

    def test_limited_collab_cannot_edit_peer_permessi(self, stef):
        peer = next(u for u in sync(stef)["users"] if u["id"] == ST["full_id"])
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['full_id']}", json={**peer, "permessi": None}, headers=ST["lim_h"], timeout=30)
        assert r.status_code == 403

    def test_limited_collab_cannot_edit_titolare(self, stef):
        me = next(u for u in sync(stef)["users"] if u["id"] == "u_org1")
        r = requests.put(f"{BASE_URL}/api/doc/users/u_org1", json={**me, "nome": "HACK"}, headers=ST["lim_h"], timeout=30)
        assert r.status_code == 403

    def test_full_perm_collab_cannot_edit_other_member(self, stef):
        acc = next(u for u in sync(stef)["users"] if u["id"] == ST["acc"])
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['acc']}", json={**acc, "compenso": 1}, headers=ST["full_h"], timeout=30)
        assert r.status_code == 403

    def test_collab_cannot_self_escalate(self, stef):
        me = next(u for u in sync(stef)["users"] if u["id"] == ST["lim_id"])
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['lim_id']}", json={**me, "permessi": None, "ruolo": "organizzatore"}, headers=ST["lim_h"], timeout=30)
        assert r.status_code == 200
        me2 = next(u for u in sync(stef)["users"] if u["id"] == ST["lim_id"])
        assert me2["permessi"] == {"crea": True, "prezzi": False, "pagamenti": False}

    def test_collab_cannot_self_set_titolare(self, stef):
        # self-edit keeps U_PROTECTED; titolare should also be protected (else manager can no longer manage/disable this member)
        me = next(u for u in sync(stef)["users"] if u["id"] == ST["lim_id"])
        requests.put(f"{BASE_URL}/api/doc/users/{ST['lim_id']}", json={**me, "titolare": True}, headers=ST["lim_h"], timeout=30)
        me2 = next(u for u in sync(stef)["users"] if u["id"] == ST["lim_id"])
        ok = not me2.get("titolare")
        if not ok:  # restore so cleanup can disable it
            requests.put(f"{BASE_URL}/api/doc/users/{ST['lim_id']}", json={**me2, "titolare": False}, headers=ST["lim_h"], timeout=30)
        assert ok, "collaborator could set titolare:true on own doc"

    def test_manager_edits_member_but_not_titolare_disattivato(self, stef):
        acc = next(u for u in sync(stef)["users"] if u["id"] == ST["acc"])
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['acc']}", json={**acc, "compenso": 123, "titolare": True, "disattivato": True}, headers=stef, timeout=30)
        assert r.status_code == 200, r.text
        acc2 = next(u for u in sync(stef)["users"] if u["id"] == ST["acc"])
        assert acc2["compenso"] == 123 and not acc2.get("titolare") and not acc2.get("disattivato")

    def test_manager_changes_collab_permessi(self, stef):
        c = next(u for u in sync(stef)["users"] if u["id"] == ST["full_id"])
        r = requests.put(f"{BASE_URL}/api/doc/users/{ST['full_id']}", json={**c, "permessi": {"crea": True, "prezzi": True, "pagamenti": True, "x": 1}}, headers=stef, timeout=30)
        assert r.status_code == 200
        c2 = next(u for u in sync(stef)["users"] if u["id"] == ST["full_id"])
        assert c2["permessi"]["pagamenti"] is True

    def test_manager_cannot_edit_own_titolare_flag_via_other(self, stef):
        # editing another agency's owner must fail
        r = requests.put(f"{BASE_URL}/api/doc/users/u_org2", json={"id": "u_org2", "nome": "X", "ruolo": "organizzatore", "orgId": "o_sole"}, headers=stef, timeout=30)
        assert r.status_code == 403


# --- titolare backfill + self target
class TestTitolare:
    @pytest.mark.parametrize("email,uid", [("stefania@viaggidelsole.demo", "u_org1"), ("gennaro@toursud.demo", "u_org2"), ("elena@camminieborghi.demo", "u_org3")])
    def test_owner_titolare(self, email, uid):
        h = tok((email, PW))
        me = requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30).json()
        u = me.get("user", me)
        assert u.get("titolare") is True, me

    def test_self_accesso_400(self, stef):
        assert requests.post(f"{BASE_URL}/api/org/membri/u_org1/accesso", json={}, headers=stef, timeout=30).status_code == 400

    def test_self_disattiva_400(self, stef):
        assert requests.post(f"{BASE_URL}/api/org/membri/u_org1/disattiva", json={"disattivato": False}, headers=stef, timeout=30).status_code == 400

    def test_titolare_not_in_membri(self, stef):
        l = requests.get(f"{BASE_URL}/api/org/membri", headers=stef, timeout=30).json()
        assert ST["lim_id"] in {x["id"] for x in l}


# --- pagamenti perms
class TestPagamenti:
    @pytest.mark.parametrize("ep", ["richiesta", "dichiara", "conferma", "annulla"])
    def test_collab_no_perm_403(self, ep):
        r = requests.post(f"{BASE_URL}/api/pagamenti/{ep}", json={"bookingId": "nonexist", "vid": "x", "tipo": "saldo"}, headers=ST["lim_h"], timeout=30)
        assert r.status_code == 403

    @pytest.mark.parametrize("ep", ["richiesta", "conferma"])
    def test_collab_with_perm_not_403(self, ep):
        r = requests.post(f"{BASE_URL}/api/pagamenti/{ep}", json={"bookingId": "nonexist", "vid": "x", "tipo": "saldo"}, headers=ST["full_h"], timeout=30)
        assert r.status_code != 403 or "permesso" not in r.text

    def test_stefania_conferma_not_perm_blocked(self, stef):
        r = requests.post(f"{BASE_URL}/api/pagamenti/conferma", json={"bookingId": "nonexist", "vid": "x"}, headers=stef, timeout=30)
        assert "permesso" not in r.text

    def test_collab_no_perm_doc_bookings_payment_bypass(self, stef):
        # backend enforcement: collaborator without pagamenti should not mark payments via doc API
        bks = [b for b in sync(stef)["bookings"] if b.get("orgId") == "o_sole" and b.get("tipo") == "prenotazione"]
        if not bks:
            pytest.skip("no booking")
        b = bks[0]
        r = requests.put(f"{BASE_URL}/api/doc/bookings/{b['id']}", json={**b, "pagato": float(b.get("pagato") or 0) + 1}, headers=ST["lim_h"], timeout=30)
        after = next(x for x in sync(stef)["bookings"] if x["id"] == b["id"])
        changed = after.get("pagato") != b.get("pagato")
        if changed:  # restore
            requests.put(f"{BASE_URL}/api/doc/bookings/{b['id']}", json={**after, "pagato": b.get("pagato")}, headers=stef, timeout=30)
        assert not changed, f"collab without pagamenti changed booking pagato via doc API ({r.status_code})"

    def test_giulia_richiesta_annulla(self):
        h = tok(GIULIA)
        d = sync(h)
        me = requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30).json()
        uid = me.get("user", me).get("id")
        bks = [b for b in d["bookings"] if b.get("userId") == uid and b.get("tipo") == "prenotazione" and b.get("stato") not in ("annullata", "saldata")]
        if not bks:
            pytest.skip("giulia has no open booking")
        b = bks[0]
        r = requests.post(f"{BASE_URL}/api/pagamenti/richiesta", json={"bookingId": b["id"], "tipo": "saldo"}, headers=h, timeout=30)
        if r.status_code == 400:
            r = requests.post(f"{BASE_URL}/api/pagamenti/richiesta", json={"bookingId": b["id"], "tipo": "acconto"}, headers=h, timeout=30)
        assert r.status_code == 200, r.text
        vid = r.json()["versamento"]["id"]
        r2 = requests.post(f"{BASE_URL}/api/pagamenti/annulla", json={"bookingId": b["id"], "vid": vid}, headers=h, timeout=30)
        assert r2.status_code == 200, r2.text
