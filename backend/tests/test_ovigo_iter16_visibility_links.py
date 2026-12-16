# OVIGO iteration 16: unverified-org tour visibility in /api/sync, invite/reset links from request origin, org verify flow
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")
CLIENT = ("giulia.rossi@demo.it", "Ovigo2026!")
AGENCY = ("stefania@viaggidelsole.demo", "Ovigo2026!")
BOOKED = ("roberto.ferrara@demo.it", "Ovigo2026!")  # has a booking on t_assisi (o_cammini)
CREATED = {"orgs": [], "users": [], "tours": []}


def tok(email, pw):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login failed {email}: {r.status_code}")
    return r.json()["token"]


def H(t):
    return {"Authorization": f"Bearer {t}"}


def sync(h=None):
    r = requests.get(f"{BASE_URL}/api/sync", headers=h or {}, timeout=60)
    assert r.status_code == 200
    return r.json()["docs"]


def tour_ids(docs):
    return {t["id"] for t in docs.get("tours", [])}


@pytest.fixture(scope="module")
def admin():
    return H(tok(*ADMIN))


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for tid in CREATED["tours"]:
        requests.delete(f"{BASE_URL}/api/doc/tours/{tid}", headers=admin, timeout=30)
    for uid in CREATED["users"]:
        requests.delete(f"{BASE_URL}/api/doc/users/{uid}", headers=admin, timeout=30)
    for oid in CREATED["orgs"]:
        requests.delete(f"{BASE_URL}/api/doc/orgs/{oid}", headers=admin, timeout=30)


def new_org(admin, verificato=False):
    s = uuid.uuid4().hex[:8]
    b = {"org": {"nome": f"TEST_Iter16 {s}", "cellulare": "3330000000", "indirizzo": "Via Test 1", "regione": "Lazio", "citta": "Roma"},
         "titolare": {"nome": "TEST_Tit", "cognome": "Iter", "email": f"test_it16_{s}@example.com"}, "verificato": verificato}
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori", json=b, headers=admin, timeout=30)
    assert r.status_code == 200, r.text
    j = r.json()
    CREATED["orgs"].append(j["orgId"])
    CREATED["users"].append(j["userId"])
    return j, b


# --- o_cammini (unverified demo org) visibility
def test_o_cammini_unverified_state(admin):
    o = {x["id"]: x for x in sync(admin)["orgs"]}
    assert o["o_cammini"]["verificato"] is False


def test_anon_does_not_see_unverified_tours():
    ids = tour_ids(sync())
    assert "t_assisi" not in ids
    assert len(ids) > 0  # verified orgs' tours still public


def test_client_without_booking_does_not_see():
    assert "t_assisi" not in tour_ids(sync(H(tok(*CLIENT))))


def test_other_agency_does_not_see():
    assert "t_assisi" not in tour_ids(sync(H(tok(*AGENCY))))


def test_admin_sees():
    assert "t_assisi" in tour_ids(sync(H(tok(*ADMIN))))


def test_booked_client_still_sees():
    d = sync(H(tok(*BOOKED)))
    assert "t_assisi" in tour_ids(d)
    assert any(b.get("tourId") == "t_assisi" for b in d.get("bookings", []))


def test_anon_no_bookings_of_unverified_tours():
    d = sync()
    assert not any(b.get("tourId") == "t_assisi" for b in d.get("bookings", []))


# --- new unverified org: owner sees its tour, others don't, after verify everyone does
def test_owner_sees_unverified_tour_and_verify_flow(admin):
    j, b = new_org(admin, verificato=False)
    tkn = j["link"].split("#reset-")[1]
    r = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": tkn, "password": "TestPass123!"}, timeout=30)
    assert r.status_code == 200
    owner = H(r.json()["token"])
    tid = "t_test_" + uuid.uuid4().hex[:8]
    t = {"titolo": "TEST_tour iter16", "orgId": j["orgId"], "stato": "pubblicato", "prezzo": 100, "dataInizio": "2027-05-01", "dataFine": "2027-05-03"}
    r = requests.put(f"{BASE_URL}/api/doc/tours/{tid}", json=t, headers=owner, timeout=30)
    assert r.status_code == 200, r.text
    CREATED["tours"].append(tid)
    assert tid in tour_ids(sync(owner))
    assert tid not in tour_ids(sync())
    assert tid not in tour_ids(sync(H(tok(*AGENCY))))
    # admin verifies
    org = next(o for o in sync(admin)["orgs"] if o["id"] == j["orgId"])
    org["verificato"] = True
    r = requests.put(f"{BASE_URL}/api/doc/orgs/{j['orgId']}", json=org, headers=admin, timeout=30)
    assert r.status_code == 200
    assert tid in tour_ids(sync())
    assert tid in tour_ids(sync(H(tok(*CLIENT))))
    # suspend
    org = next(o for o in sync(admin)["orgs"] if o["id"] == j["orgId"])
    org["verificato"] = False
    requests.put(f"{BASE_URL}/api/doc/orgs/{j['orgId']}", json=org, headers=admin, timeout=30)
    assert tid not in tour_ids(sync())


def test_client_cannot_book_unverified_tour():
    c = H(tok(*CLIENT))
    me = requests.get(f"{BASE_URL}/api/auth/me", headers=c, timeout=30).json()["user"]
    bid = "b_test_" + uuid.uuid4().hex[:8]
    r = requests.put(f"{BASE_URL}/api/doc/bookings/{bid}", json={"tourId": "t_assisi", "userId": me["id"], "tipo": "desiderio", "pax": 1}, headers=c, timeout=30)
    assert r.status_code == 403


# --- links use request origin
def test_invite_link_uses_request_host(admin):
    j, _ = new_org(admin, verificato=True)
    assert j["link"].startswith(BASE_URL + "/#reset-"), j["link"]
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{j['orgId']}/invito", headers=admin, timeout=30)
    assert r.status_code == 200
    link = r.json()["link"]
    assert link.startswith(BASE_URL + "/#reset-")
    r = requests.post(f"{BASE_URL}/api/auth/reset", json={"token": link.split("#reset-")[1], "password": "TestPass123!"}, timeout=30)
    assert r.status_code == 200


def test_invite_link_follows_origin_header(admin):
    j, _ = new_org(admin, verificato=True)
    h = dict(admin)
    h["Origin"] = BASE_URL
    r = requests.post(f"{BASE_URL}/api/admin/organizzatori/{j['orgId']}/invito", headers=h, timeout=30)
    assert r.json()["link"].startswith(BASE_URL + "/#reset-")


def test_forgot_ok():
    r = requests.post(f"{BASE_URL}/api/auth/forgot", json={"email": "nobody_test@example.com"}, timeout=30)
    assert r.status_code == 200 and r.json()["ok"] is True
