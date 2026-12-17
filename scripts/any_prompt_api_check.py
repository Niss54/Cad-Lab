"""Checks the any-prompt flow on a running API: a question, a run for a typed-in device, replace, no device, stop."""
# usage, on the GX10 under the Qwen lock (it starts two short runs and stops them; it won't start if the API is busy):
#   flock ~/qwen.lock python scripts/any_prompt_api_check.py --base http://127.0.0.1:8080

import argparse
import sys
import time

import httpx

PHONE = "A stand for my phone"
SIZES = "71 x 147 x 8 mm"


def main() -> int:
    ap = argparse.ArgumentParser(description="End-to-end check of the any-prompt flow on a running API.")
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    args = ap.parse_args()
    failed = 0

    def check(ok: bool, what: str, detail: str = "") -> bool:
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {what}{'' if ok or not detail else ': ' + detail}", flush=True)
        return ok

    with httpx.Client(base_url=args.base, timeout=60) as http:
        status = http.get("/status").json()
        if status.get("live_run") or status.get("review"):
            print(f"SKIP  the API is busy ({status.get('live_run') or status.get('review')}): nothing started")
            return 2
        if status.get("replay"):
            print("SKIP  the API is in replay mode: it never reads a request")
            return 2

        def start(request: str) -> dict:
            r = http.post("/runs", json={"request": request, "device_id": None, "n_designers": 2, "mode": "grammar"})
            if r.status_code != 200:
                return {"error": f"{r.status_code} {r.text[:200]}"}
            return r.json()

        def idle(seconds: float = 15) -> bool:
            until = time.monotonic() + seconds
            while time.monotonic() < until:
                if not http.get("/status").json().get("live_run"):
                    return True
                time.sleep(0.3)
            return False

        first = second = None
        try:
            asked = start(PHONE)
            check("question" in asked and "phone" in asked.get("question", "").lower() and "run_id" not in asked,
                  "a device with no sizes is answered with a question", str(asked)[:200])
            check(http.get("/status").json().get("live_run") is None, "the question started no run")

            first = start(f"{PHONE}\n{SIZES}").get("run_id")
            if check(bool(first), "the same request with the sizes appended starts a run"):
                twin = http.get(f"/runs/{first}/twin")
                body = twin.json() if twin.status_code == 200 else {}
                check(body.get("id", "").startswith("tmp_") and body.get("name", "").endswith("(from your numbers, not measured)")
                      and body.get("accuracy") == "estimated" and [round(v) for v in body.get("bbox_mm", [])] == [71, 8, 147],
                      "its device is a twin from the person's numbers, labelled as not measured", str(body)[:200])

            second = start("A cup").get("run_id")
            if check(bool(second) and second != first, "a new request during the run starts at once (no 409)"):
                until = time.monotonic() + 8
                old = {}
                while time.monotonic() < until:
                    old = http.get(f"/runs/{first}").json()["run"] if first else {}
                    if old.get("error"):
                        break
                    time.sleep(0.3)
                check(old.get("error") == "replaced by a new request", "the old run ended as replaced by a new request",
                      str(old.get("error")))
                check(http.get("/status").json().get("live_run") == second, "the new run holds the GX10")
                check(http.get(f"/runs/{second}/twin").status_code == 404, "a part with no device has no twin")
                check(http.get(f"/runs/{second}").json()["run"]["device_id"] == "none", "its run is stored with device none")
        finally:
            # never leave a run going behind
            for run_id in (second, first):
                if run_id and http.get("/status").json().get("live_run") == run_id:
                    stopped = http.post(f"/runs/{run_id}/cancel")
                    check(stopped.status_code == 200, f"Stop ends {run_id}", stopped.text[:120])
            check(idle(), "the API is idle again")
        if second:
            check(http.get(f"/runs/{second}").json()["run"].get("error") == "stopped by user", "the stopped run says stopped by user")
    print("ALL PASS" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
