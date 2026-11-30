import time
import httpx
from concurrent.futures import ThreadPoolExecutor

BASE = "http://127.0.0.1:8000"
CONDITIONS = [("Light", 1, 20), ("Medium", 10, 100), ("Heavy", 30, 300)]

token = httpx.post(f"{BASE}/api/auth/login",
                   json={"username": "demo", "password": "demo12345"}).json()["access_token"]
H = {"Authorization": f"Bearer {token}"}


def one(_):
    t = time.perf_counter()
    try:
        ok = httpx.get(f"{BASE}/api/dashboard", headers=H, timeout=30).status_code == 200
    except Exception:
        ok = False
    return time.perf_counter() - t, ok


for name, users, total in CONDITIONS:
    start = time.perf_counter()
    with ThreadPoolExecutor(users) as pool:
        res = list(pool.map(one, range(total)))
    secs = time.perf_counter() - start
    times = sorted(t for t, _ in res)
    errors = sum(1 for _, ok in res if not ok)
    print(f"{name}: {users} users, {total} requests | avg {sum(times)/len(times)*1000:.0f} ms, "
          f"p95 {times[int(len(times)*0.95)-1]*1000:.0f} ms | "
          f"{total/secs:.1f} req/s | errors {errors/total*100:.1f}%")