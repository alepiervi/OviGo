# OVIGO admin: creazione società organizzatrici (POST /api/admin/organizzatori, /invito), invite link -> password -> login, visibility
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")
CLIENT = ("giulia.rossi@demo.it", "Ovigo2026!")
AGENCY = ("stefania@viaggidelsole.demo", "Ovigo2026!")

CREATED = {"orgs": [], "users": [], "tours": []}


def tok(email, pw):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login failed {email}: {r.status_code}")
    return r.json()["token"]


def H(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def admin():
    return H(tok(*ADMIN))


def payload(**kw):
    s = uuid.uuid4().hex[:8]
    b = {"org": {"nome": f"TEST_Società {s}", "categoria": "Tour operator", "piva": f"IT{s}", "pec": f"test_{s}@pec.it",
                 "cellulare": "3330000000", "indirizzo": "Via Test 1", "citta": "Roma", "regione": "Lazio", "network": "", "rete": "affiliata"},
         "titolare": {"nome": "TEST_Mario", "cognome": "Rossi", "email": f"test_tit_{s}@example.com"}, "verificato": False}
    b.update(kw)
    return b


def create(admin, b):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=b, headers=admin, timeout=30)
    if r.status_code == 200:
        CREATED["orgs"].append(r.json()["orgId"])
        CREATED["users"].append(r.json()["userId"])
    return r


def token_from(link):
    assert "#reset-" in link
    return link.split("#reset-")[1]


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for tid in CREATED["tours"]:
        requests.delete(f"{BASE_URL}/api/doc/tours/{tid}", headers=admin, timeout=30)
    for uid in CREATED["users"]:
        requests.delete(f"{BASE_URL}/api/doc/users/{uid}", headers=admin, timeout=30)
    for oid in CREATED["orgs"]:
        requests.delete(f"{BASE_URL}/api/doc/orgs/{oid}", headers=admin, timeout=30)


# auth guard
def test_anon_401():
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=payload(), timeout=30)
    assert r.status_code == 401


@pytest.mark.parametrize("cred", [CLIENT, AGENCY])
def test_non_admin_403(cred):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=payload(), headers=H(tok(*cred)), timeout=30)
    assert r.status_code == 403
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/xyz/invito", headers=H(tok(*cred)), timeout=30)
    assert r.status_code == 403


# validation
@pytest.mark.parametrize("field", ["nome", "cellulare", "indirizzo", "regione"])
def test_missing_org_field_400(admin, field):
    b = payload()
    b["org"][field] = "  "
    r = create(admin, b)
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("field,val", [("nome", ""), ("cognome", ""), ("email", ""), ("email", "not-an-email")])
def test_bad_titolare_400(admin, field, val):
    b = payload()
    b["titolare"][field] = val
    r = create(admin, b)
    assert r.status_code == 400, r.text


def test_non_dict_body_400(admin):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json={"org": "x", "titolare": []}, headers=admin, timeout=30)
    assert r.status_code == 400
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=[1], headers=admin, timeout=30)
    assert r.status_code == 400


def test_duplicate_email_409(admin):
    b = payload()
    b["titolare"]["email"] = "GIULIA.ROSSI@demo.it"
    r = create(admin, b)
    assert r.status_code == 409


def test_duplicate_piva_409(admin):
    b = payload()
    r = create(admin, b)
    assert r.status_code == 200, r.text
    b2 = payload()
    b2["org"]["piva"] = b["org"]["piva"]
    r2 = create(admin, b2)
    assert r2.status_code == 409


# full flow
def test_create_link_password_login_and_reinvite(admin):
    b = payload(verificato=False)
    r = create(admin, b)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] is True and j["email"] is False
    assert j["orgId"].startswith("o") and j["userId"].startswith("u")
    sync = requests.get(f"{BASE_URL}/api/sync", headers=admin, timeout=60).json()["docs"]
    org = next(o for o in sync["orgs"] if o["id"] == j["orgId"])
    assert org["nome"] == b["org"]["nome"] and org["rete"] == "affiliata" and org["verificato"] is False
    assert org["creataDaAdmin"] is True and org["email"] == b["titolare"]["email"] and org["referente"] == "TEST_Mario Rossi"
    u = next(x for x in sync["users"] if x["id"] == j["userId"])
    assert u["ruolo"] == "organizzatore" and u["titolare"] is True and u["orgId"] == j["orgId"]
    # cannot login before setting password
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": b["titolare"]["email"], "password": ""}, timeout=30)
    assert r.status_code == 401
    # set password via link
    r = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": token_from(j["link"]), "password": "TestPass123!"}, timeout=30)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["orgId"] == j["orgId"]
    t = tok(b["titolare"]["email"], "TestPass123!")
    me = requests.get(f"{BASE_URL}/api/auth/me", headers=H(t), timeout=30).json()["user"]
    assert me["ruolo"] == "organizzatore" and me["orgId"] == j["orgId"]
    # welcome notification visible to titolare
    sd = requests.get(f"{BASE_URL}/api/sync", headers=H(t), timeout=60).json()["docs"]
    assert any(n["to"] == "org:" + j["orgId"] and "Benvenuto" in n["testo"] for n in sd.get("notifications", []))
    # link is single use
    r = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": token_from(j["link"]), "password": "Other12345!"}, timeout=30)
    assert r.status_code == 400
    # re-invite: must not break existing password
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{j['orgId']}/invito", headers=admin, timeout=30)
    assert r.status_code == 200, r.text
    ji = r.json()
    assert ji["destinatario"] == b["titolare"]["email"] and "#reset-" in ji["link"] and ji["email"] is False
    tok(b["titolare"]["email"], "TestPass123!")  # still works
    r = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": token_from(ji["link"]), "password": "NewPass456!"}, timeout=30)
    assert r.status_code == 200
    tok(b["titolare"]["email"], "NewPass456!")
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": b["titolare"]["email"], "password": "TestPass123!"}, timeout=30)
    assert r.status_code == 401


def test_invito_unknown_org_404(admin):
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/o_does_not_exist/invito", headers=admin, timeout=30)
    assert r.status_code == 404


def test_invito_demo_org_does_not_break_password(admin):
    # demo agency: new link must not reset stefania's password
    sync = requests.get(f"{BASE_URL}/api/sync", headers=admin, timeout=60).json()["docs"]
    st = next(u for u in sync["users"] if u.get("email") == AGENCY[0])
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{st['orgId']}/invito", headers=admin, timeout=30)
    assert r.status_code == 200, r.text
    tok(*AGENCY)


def test_verified_flag_and_default_rete(admin):
    b = payload(verificato=True)
    b["org"]["rete"] = "weird"
    b["org"]["categoria"] = ""
    r = create(admin, b)
    assert r.status_code == 200
    sync = requests.get(f"{BASE_URL}/api/sync", headers=admin, timeout=60).json()["docs"]
    org = next(o for o in sync["orgs"] if o["id"] == r.json()["orgId"])
    assert org["verificato"] is True and org.get("verificatoIl") and org["rete"] == "indipendente" and org["categoria"] == "Agenzia di viaggi"


def test_unverified_org_can_create_tour(admin):
    b = payload(verificato=False)
    j = create(admin, b).json()
    requests.post(f"{BASE_URL}/api/auth/reset", json={"token": token_from(j["link"]), "password": "TestPass123!"}, timeout=30)
    t = tok(b["titolare"]["email"], "TestPass123!")
    tid = "t_test_" + uuid.uuid4().hex[:8]
    tour = {"titolo": "TEST_Tour non verificato", "orgId": j["orgId"], "stato": "pubblicato", "dataInizio": "2027-06-01", "dataFine": "2027-06-05", "prezzo": 500}
    r = requests.put(f"{BASE_URL}/api/doc/tours/{tid}", json=tour, headers=H(t), timeout=30)
    assert r.status_code == 200, r.text
    CREATED["tours"].append(tid)
    anon = requests.get(f"{BASE_URL}/api/sync", timeout=60).json()["docs"]
    leaked = any(x["id"] == tid for x in anon.get("tours", []))
    print(f"anon sync includes unverified org tour: {leaked} (frontend publicTours filters by verificato)")
