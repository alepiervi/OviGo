# Checks cron notifications: first creation via cron notifies both agencies; manual genera before cron suppresses them
import time, uuid, requests
from pymongo import MongoClient
BASE = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
SECRET = [l.split("=", 1)[1].strip() for l in open("/app/backend/.env") if l.startswith("WEBHOOK_CRON_SECRET=")][0]
db = MongoClient("mongodb://localhost:27017")["ovigo"]
def tok(e, p="Ovigo2026!"): return {"Authorization": "Bearer " + requests.post(f"{BASE}/api/auth/login", json={"email": e, "password": p}).json()["token"]}
A, S, E = tok("admin@ovigo.it", "OvigoAdmin2026!"), tok("stefania@viaggidelsole.demo"), tok("elena@camminieborghi.demo")
cli = db.users.find_one({"_id": {"$exists": True}, "ruolo": "cliente"})["_id"]
PREV = "2026-11"
tA, tB = "t_TEST_ecA" + uuid.uuid4().hex[:6], "t_TEST_ecB" + uuid.uuid4().hex[:6]
bA, bB = "bTESTecA" + uuid.uuid4().hex[:6], "bTESTecB" + uuid.uuid4().hex[:6]
idA, idB = f"es_{PREV}_o_sole_o_cammini", f"es_{PREV}_o_cammini_o_sole"
assert not db.estratti.find_one({"_id": idA}) and not db.estratti.find_one({"_id": idB}), "pairs already exist"
t0 = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
try:
    tour = {"titolo": "TEST_ cron tour", "tipo": "pullman", "dataInizio": "2027-03-10", "dataFine": "2027-03-10", "stato": "bozza", "commRivendita": 10, "commRivenditaTipo": "fisso"}
    print(requests.put(f"{BASE}/api/doc/tours/{tA}", headers=S, json={**tour, "orgId": "o_sole"}).status_code)
    print(requests.put(f"{BASE}/api/doc/tours/{tB}", headers=E, json={**tour, "orgId": "o_cammini"}).status_code)
    bk = {"userId": cli, "tipo": "prenotazione", "stato": "bloccata", "pax": 2, "totale": 100, "createdAt": "2026-11-20T10:00:00.000Z"}
    cron = lambda: requests.post(f"{BASE}/api/cron/estratti", headers={"Authorization": "Bearer " + SECRET, "X-Webhook-Id": "TEST_" + uuid.uuid4().hex}, json={})
    print(requests.put(f"{BASE}/api/doc/bookings/{bA}", headers=E, json={**bk, "tourId": tA, "orgId": "o_sole", "rivenditoreOrgId": "o_cammini"}).status_code)
    print("cron1", cron().json()); time.sleep(4)
    print("A:", db.estratti.find_one({"_id": idA}, {"totale": 1, "stato": 1}), list(db.notifications.find({"estrattoId": idA, "createdAt": {"$gte": t0}}, {"to": 1, "testo": 1})))
    print(requests.put(f"{BASE}/api/doc/bookings/{bB}", headers=S, json={**bk, "tourId": tB, "orgId": "o_cammini", "rivenditoreOrgId": "o_sole"}).status_code)
    print("manual genera", requests.post(f"{BASE}/api/estratti/genera", headers=E, json={"mese": PREV}).json())
    print("cron2", cron().json()); time.sleep(4)
    print("B:", db.estratti.find_one({"_id": idB}, {"totale": 1, "stato": 1}), list(db.notifications.find({"estrattoId": idB, "createdAt": {"$gte": t0}}, {"to": 1, "testo": 1})))
finally:
    for c, i in [("bookings", bA), ("bookings", bB), ("tours", tA), ("tours", tB)]:
        print("del", c, i, requests.delete(f"{BASE}/api/doc/{c}/{i}", headers=A).status_code)
    print(requests.post(f"{BASE}/api/estratti/genera", headers=A, json={"mese": PREV}).json())
    print("cleanup", db.notifications.delete_many({"estrattoId": {"$in": [idA, idB]}, "createdAt": {"$gte": t0}}).deleted_count,
          db.estratti.delete_many({"_id": {"$in": [idA, idB]}}).deleted_count)
    print("nov main:", db.estratti.find_one({"_id": "es_2026-11_o_sud_o_sole"}, {"righe": 0}))
