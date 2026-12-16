# OVIGO iter17: admin org creation required fields + temporary 36h password (mustChange) flow
import os
import time
import uuid
import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("DB_NAME", "ovigo")]
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")
CREATED = {"orgs": [], "users": []}


def login(email, pw):
    return requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)


def H(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def admin():
    r = login(*ADMIN)
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return H(r.json()["token"])


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for uid in CREATED["users"]:
        requests.delete(f"{BASE_URL}/api/doc/users/{uid}", headers=admin, timeout=30)
        db.auth.delete_one({"_id": uid})
    for oid in CREATED["orgs"]:
        requests.delete(f"{BASE_URL}/api/doc/orgs/{oid}", headers=admin, timeout=30)


def minimal(pw=None, **tit):
    s = uuid.uuid4().hex[:8]
    b = {"org": {"nome": f"TEST_Min {s}"}, "titolare": {"nome": "TEST_Ugo", "cognome": "Prova", "email": f"test_tp_{s}@example.com"}}
    b["titolare"].update(tit)
    if pw is not None:
        b["passwordTemp"] = pw
    return b


def create(admin, b):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=b, headers=admin, timeout=30)
    if r.status_code == 200:
        CREATED["orgs"].append(r.json()["orgId"])
        CREATED["users"].append(r.json()["userId"])
    return r


# --- required fields
@pytest.mark.parametrize("mut", ["nome_org", "nome", "cognome", "email", "bad_email"])
def test_required_fields(admin, mut):
    b = minimal()
    if mut == "nome_org":
        b["org"]["nome"] = " "
    elif mut == "bad_email":
        b["titolare"]["email"] = "nope"
    else:
        b["titolare"][mut] = ""
    r = create(admin, b)
    assert r.status_code == 400, r.text


def test_create_minimal_invite_link(admin):
    r = create(admin, minimal())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["passwordTemp"] is False and d["link"] and "#reset-" in d["link"] and d["scade"] is None


@pytest.mark.parametrize("pw", ["abc12", "abcdefghij", "1234567890"])
def test_temp_pw_weak_rejected(admin, pw):
    b = minimal(pw)
    r = create(admin, b)
    assert r.status_code == 400, r.text
    # no org/user should have been created
    assert db.users.find_one({"email": b["titolare"]["email"]}) is None


STATE = {}


def test_create_with_temp_pw(admin):
    b = minimal("Temp1234xy")
    t0 = time.time() * 1000
    r = create(admin, b)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["passwordTemp"] is True and d["link"] is None and d["scade"]
    a = db.auth.find_one({"_id": d["userId"]})
    assert a["mustChange"] is True
    assert abs(a["tempExp"] - (t0 + 36 * 3600e3)) < 120e3
    STATE.update(email=b["titolare"]["email"], uid=d["userId"], oid=d["orgId"])


def test_login_must_change_and_gating():
    r = login(STATE["email"], "Temp1234xy")
    assert r.status_code == 200 and r.json()["mustChange"] is True
    h = H(r.json()["token"])
    me = requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30)
    assert me.status_code == 200 and me.json()["mustChange"] is True
    w = requests.put(f"{BASE_URL}/api/doc/orgs/{STATE['oid']}", json={"nome": "x"}, headers=h, timeout=30)
    assert w.status_code == 403 and "password temporanea" in w.json()["detail"]
    s = requests.get(f"{BASE_URL}/api/sync", headers=h, timeout=30)
    assert s.status_code == 200
    anon = requests.get(f"{BASE_URL}/api/sync", timeout=30).json()
    sj = s.json()
    assert sorted(sj.keys()) == sorted(anon.keys())
    assert not sj.get("me") and not sj.get("user")
    # validations on change
    for new in ("short1", "Temp1234xy"):
        p = requests.post(f"{BASE_URL}/api/auth/password", json={"new": new}, headers=h, timeout=30)
        assert p.status_code == 400, (new, p.text)
    p = requests.post(f"{BASE_URL}/api/auth/password", json={"new": "Nuova5678zz"}, headers=h, timeout=30)
    assert p.status_code == 200
    h2 = H(p.json()["token"])
    me2 = requests.get(f"{BASE_URL}/api/auth/me", headers=h2, timeout=30).json()
    assert me2["mustChange"] is False
    # old token invalid
    assert requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30).status_code == 401
    assert login(STATE["email"], "Temp1234xy").status_code == 401
    r3 = login(STATE["email"], "Nuova5678zz")
    assert r3.status_code == 200 and r3.json()["mustChange"] is False
    STATE["tok"] = r3.json()["token"]


def test_reinvite_with_temp_pw_and_expiry(admin):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{STATE['oid']}/invito", json={"passwordTemp": "Altra9876q"}, headers=admin, timeout=30)
    assert r.status_code == 200 and r.json()["passwordTemp"] is True and r.json()["link"] is None
    # old session closed
    assert requests.get(f"{BASE_URL}/api/auth/me", headers=H(STATE["tok"]), timeout=30).status_code == 401
    assert login(STATE["email"], "Nuova5678zz").status_code == 401
    lr = login(STATE["email"], "Altra9876q")
    assert lr.status_code == 200 and lr.json()["mustChange"] is True
    h = H(lr.json()["token"])
    # weak temp on invito rejected
    bad = requests.post(f"{BASE_URL}/api/admin/organizzatori/{STATE['oid']}/invito", json={"passwordTemp": "abc"}, headers=admin, timeout=30)
    assert bad.status_code == 400
    # simulate expiry
    db.auth.update_one({"_id": STATE["uid"]}, {"$set": {"tempExp": 1}})
    e = login(STATE["email"], "Altra9876q")
    assert e.status_code == 401 and "scaduta" in e.json()["detail"]
    assert requests.get(f"{BASE_URL}/api/auth/me", headers=h, timeout=30).status_code == 401


def test_link_flow_clears_must_change(admin):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{STATE['oid']}/invito", json={}, headers=admin, timeout=30)
    assert r.status_code == 200 and r.json()["link"] and "#reset-" in r.json()["link"]
    tok = r.json()["link"].split("#reset-")[1]
    rr = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": tok, "password": "Reset4321ab"}, timeout=30)
    assert rr.status_code == 200
    a = db.auth.find_one({"_id": STATE["uid"]})
    assert "mustChange" not in a and "tempExp" not in a
    lr = login(STATE["email"], "Reset4321ab")
    assert lr.status_code == 200 and lr.json()["mustChange"] is False


def test_invito_no_body(admin):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{STATE['oid']}/invito", headers=admin, timeout=30)
    assert r.status_code == 200 and r.json()["link"]
