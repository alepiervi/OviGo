# Setup/cleanup for estratti e2e UI test: python estratti_e2e_setup.py setup|cleanup
import sys, json, requests
from pymongo import MongoClient
BASE = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
db = MongoClient("mongodb://localhost:27017")["ovigo"]
TID = "t_TEST_es_e2e"
def tok(e, p="Ovigo2026!"): return {"Authorization": "Bearer " + requests.post(f"{BASE}/api/auth/login", json={"email": e, "password": p}).json()["token"]}
if sys.argv[1] == "setup":
    t = db.tours.find_one({"_id": "t_orvieto"}); t.pop("_id")
    t = json.loads(json.dumps(t, default=str))
    t.update({"titolo": "TEST_ Estratti E2E Orvieto", "dataInizio": "2027-02-14", "dataFine": "2027-02-14", "dataConferma": "2027-02-07",
              "programma": [], "stato": "pubblicato", "rivendibile": True, "commRivendita": 15, "commRivenditaTipo": "fisso", "orgId": "o_sole"})
    r = requests.put(f"{BASE}/api/doc/tours/{TID}", headers=tok("stefania@viaggidelsole.demo"), json=t)
    print(r.status_code, r.json()["doc"].get("commRivendita"))
else:
    A = tok("admin@ovigo.it", "OvigoAdmin2026!")
    bs = list(db.bookings.find({"tourId": TID}, {"_id": 1}))
    for b in bs:
        print("del booking", b["_id"], requests.delete(f"{BASE}/api/doc/bookings/{b['_id']}", headers=A).status_code)
    ns = list(db.notifications.find({"tourId": TID}, {"_id": 1}))
    for n in ns:
        print("del notif", n["_id"], requests.delete(f"{BASE}/api/doc/notifications/{n['_id']}", headers=A).status_code)
    print("del tour", requests.delete(f"{BASE}/api/doc/tours/{TID}", headers=A).status_code)
    for m in ["2026-12", "2026-11"]:
        print(m, requests.post(f"{BASE}/api/estratti/genera", headers=A, json={"mese": m}).json())
    print(db.estratti.find_one({"_id": "es_2026-11_o_sud_o_sole"}, {"righe": 0}))
    print(list(db.estratti.find({"mese": "2026-12"}, {"righe": 0})))
