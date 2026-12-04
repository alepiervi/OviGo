import requests
BASE = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
r = requests.post(f"{BASE}/api/auth/login", json={"email": "admin@ovigo.it", "password": "OvigoAdmin2026!"})
print(r.status_code, list(r.json().keys()))
tok = r.json().get("token")
h = {"Authorization": f"Bearer {tok}"}
items = [("bookings", "bmx9782c9ypc5"), ("bookings", "bmx978rvpvkg6"),
         ("tours", "t_TEST_comm1796401614601"),
         ("collab", "clmx9753ds4zr2"), ("collab", "clmx977ybnr2d8"),
         ("users", "umx97828t52ah"), ("users", "umx978rtmtukp")] + \
        [("notifications", n) for n in ["nmx9753gjeyct", "nmx975qbfic8e", "nmx977ye3khla", "nmx9782eolvck",
                                        "nmx9782i1u8mv", "nmx978o81ozb5", "nmx978rxyz1hy", "nmx978s03gxb4"]]
for c, i in items:
    x = requests.delete(f"{BASE}/api/doc/{c}/{i}", headers=h)
    print(c, i, x.status_code, x.text[:80])
