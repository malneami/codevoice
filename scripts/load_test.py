from __future__ import annotations

import concurrent.futures
import json
import urllib.request


BASE_URL = "http://127.0.0.1:8000"
HEADERS = {
    "Content-Type": "application/json",
    "X-Auth-Token": "pilot-token",
    "X-Actor": "load.tester",
    "X-Actor-Role": "admin",
}


def activate(index: int) -> int:
    payload = json.dumps({"location": f"Resus Room {index}"}).encode("utf-8")
    req = urllib.request.Request(f"{BASE_URL}/sessions/activate", data=payload, headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=5) as response:
        return response.status


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(activate, range(1, 31)))
    success = len([status for status in statuses if status == 200])
    print(f"load_test_success={success}/{len(statuses)}")
