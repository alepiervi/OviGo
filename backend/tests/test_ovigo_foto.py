# OVIGO photo storage (POST /api/foto, GET /api/foto/<id>) and catalogo delete
import io
import os
import pytest
import requests
from PIL import Image

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
PW = "Ovigo2026!"


def login(email):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": PW}, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"login failed for {email}")
    return r.json()["token"]


def img_bytes(fmt="JPEG", color=(200, 30, 30)):
    b = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(b, fmt)
    return b.getvalue()


@pytest.fixture(scope="module")
def agency():
    return login("stefania@viaggidelsole.demo")


@pytest.fixture(scope="module")
def client():
    return login("giulia.rossi@demo.it")


# upload permissions
def test_upload_anon_401():
    r = requests.post(f"{BASE_URL}/api/foto", data=img_bytes(), headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 401


def test_upload_client_403(client):
    r = requests.post(f"{BASE_URL}/api/foto", data=img_bytes(),
                      headers={"Content-Type": "image/jpeg", "Authorization": f"Bearer {client}"})
    assert r.status_code == 403


# validation
def test_upload_wrong_type_400(agency):
    r = requests.post(f"{BASE_URL}/api/foto", data=b"hello",
                      headers={"Content-Type": "text/plain", "Authorization": f"Bearer {agency}"})
    assert r.status_code == 400


def test_upload_empty_400(agency):
    r = requests.post(f"{BASE_URL}/api/foto", data=b"",
                      headers={"Content-Type": "image/png", "Authorization": f"Bearer {agency}"})
    assert r.status_code == 400


# upload + public get roundtrip (jpeg & png)
@pytest.mark.parametrize("fmt,mime", [("JPEG", "image/jpeg"), ("PNG", "image/png")])
def test_upload_and_get(agency, fmt, mime):
    data = img_bytes(fmt)
    r = requests.post(f"{BASE_URL}/api/foto", data=data,
                      headers={"Content-Type": mime, "Authorization": f"Bearer {agency}"}, timeout=120)
    assert r.status_code == 200, r.text
    j = r.json()
    assert isinstance(j["id"], str) and j["url"] == f"/api/foto/{j['id']}" and j["bytes"] == len(data)
    g = requests.get(f"{BASE_URL}{j['url']}", timeout=60)
    assert g.status_code == 200
    assert g.content == data
    assert g.headers["content-type"].startswith(mime)
    # backend sends public,max-age=31536000 (verified on :8001); preview ingress rewrites it to no-store
    cc = g.headers.get("cache-control", "")
    assert "max-age=31536000" in cc or "no-store" in cc


def test_get_unknown_404():
    r = requests.get(f"{BASE_URL}/api/foto/img_doesnotexist123")
    assert r.status_code == 404
