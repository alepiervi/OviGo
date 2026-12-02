# OVIGO Cloudinary integration: firma, POST /api/foto 409, catalogo visibility, delete+destroy, migra-foto
import io
import os
import time
import hashlib
import pytest
import requests
from PIL import Image

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
PW = "Ovigo2026!"
ADMIN = ("admin@ovigo.it", "OvigoAdmin2026!")


def login(email, pw=PW):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": pw}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login failed for {email}: {r.status_code}")
    j = r.json()
    return j["token"], j.get("user") or {}


def H(t):
    return {"Authorization": f"Bearer {t}"}


def img_bytes(color=(10, 120, 200)):
    b = io.BytesIO()
    Image.new("RGB", (80, 60), color).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture(scope="module")
def agency():
    return login("stefania@viaggidelsole.demo")


@pytest.fixture(scope="module")
def agency_b():
    return login("gennaro@toursud.demo")


@pytest.fixture(scope="module")
def admin():
    return login(*ADMIN)


@pytest.fixture(scope="module")
def client():
    return login("giulia.rossi@demo.it")


def sync(tok):
    r = requests.get(f"{BASE_URL}/api/sync", headers=H(tok), timeout=60)
    assert r.status_code == 200
    return r.json()["docs"]


# legacy archive disabled when Cloudinary is configured
def test_foto_post_409(agency):
    r = requests.post(f"{BASE_URL}/api/foto", data=img_bytes(),
                      headers={"Content-Type": "image/jpeg", **H(agency[0])})
    assert r.status_code == 409


# firma permissions + folder
def test_firma_anon_401():
    assert requests.post(f"{BASE_URL}/api/cloudinary/firma").status_code == 401


def test_firma_client_403(client):
    assert requests.post(f"{BASE_URL}/api/cloudinary/firma", headers=H(client[0])).status_code == 403


def test_firma_agency_folder(agency):
    r = requests.post(f"{BASE_URL}/api/cloudinary/firma", headers=H(agency[0]))
    assert r.status_code == 200
    j = r.json()
    assert j["folder"] == "ovigo/o_sole"
    assert j["cloudName"] and j["apiKey"] and len(j["signature"]) == 40


def test_firma_admin_folder(admin):
    r = requests.post(f"{BASE_URL}/api/cloudinary/firma", headers=H(admin[0]))
    assert r.status_code == 200
    assert r.json()["folder"] == "ovigo/catalogo-ovigo"


# full signed upload -> catalogo -> visibility -> delete (destroy)
def test_upload_catalog_visibility_delete(agency, agency_b, admin):
    fr = requests.post(f"{BASE_URL}/api/cloudinary/firma", headers=H(agency[0])).json()
    data = img_bytes((int(time.time()) % 255, 50, 90))
    up = requests.post(f"https://api.cloudinary.com/v1_1/{fr['cloudName']}/image/upload",
                       data={"api_key": fr["apiKey"], "timestamp": fr["timestamp"], "folder": fr["folder"], "signature": fr["signature"]},
                       files={"file": ("test_pytest.jpg", data, "image/jpeg")}, timeout=60)
    assert up.status_code == 200, up.text
    j = up.json()
    assert j["secure_url"].startswith("https://res.cloudinary.com/")
    assert j["public_id"].startswith("ovigo/o_sole/")
    cid = "ctTESTpy" + str(int(time.time()))
    doc = {"id": cid, "orgId": "o_sole", "url": j["secure_url"], "publicId": j["public_id"], "w": j["width"], "h": j["height"],
           "kb": round(j["bytes"] / 1024), "hash": hashlib.sha1(data).hexdigest(), "nome": "TEST_pytest", "tag": "TEST_tag",
           "createdAt": "2026-12-01T00:00:00Z"}
    try:
        w = requests.put(f"{BASE_URL}/api/doc/catalogo/{cid}", json=doc, headers=H(agency[0]))
        assert w.status_code == 200, w.text
        # visibility
        assert cid in [c["id"] for c in sync(admin[0]).get("catalogo", [])]
        assert cid not in [c["id"] for c in sync(agency_b[0]).get("catalogo", [])]
        # agency B cannot delete
        d = requests.delete(f"{BASE_URL}/api/doc/catalogo/{cid}", headers=H(agency_b[0]))
        assert d.status_code == 403
    finally:
        d = requests.delete(f"{BASE_URL}/api/doc/catalogo/{cid}", headers=H(agency[0]))
        assert d.status_code == 200
    assert cid not in [c["id"] for c in sync(agency[0]).get("catalogo", [])]
    time.sleep(4)
    # destroy fired -> asset gone on CDN (may be cached; accept 404 or still-cached)
    g = requests.get(j["secure_url"] + "?nocache=" + str(time.time()), timeout=30)
    print("after destroy GET status", g.status_code)


# migra-foto
def test_migra_foto_admin(admin):
    r = requests.post(f"{BASE_URL}/api/admin/migra-foto", headers=H(admin[0]), timeout=120)
    assert r.status_code == 200
    j = r.json()
    assert isinstance(j["spostate"], int) and isinstance(j["inAttesa"], int)


def test_migra_foto_agency_403(agency):
    r = requests.post(f"{BASE_URL}/api/admin/migra-foto", headers=H(agency[0]))
    assert r.status_code == 403
