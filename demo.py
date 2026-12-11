import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import time

import requests

ROOT = Path(__file__).resolve().parent
CATALOG, ORDER, PAYMENT = (f"http://127.0.0.1:{port}" for port in (5001, 5003, 5004))
SERVICES = dict(zip(("catalog", "orders", "payment"), (CATALOG, ORDER, PAYMENT)))


def read(url):
    response = requests.get(url, timeout=1)
    response.raise_for_status()
    return response.json()


def wait_for_service(service, url, process=None):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"{service} exited during startup (exit {process.returncode})")
        try:
            if read(f"{url}/health") == {"service": service, "status": "ok"}:
                return
        except requests.RequestException:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"{service} did not become ready at {url}")


def stop(process):
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=5)


def states():
    return {"catalog": read(f"{CATALOG}/products/1"),
            "payment": read(f"{PAYMENT}/accounts/1")}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def experiment(emit, name, quantity, amount, expected_votes, opening, closing):
    before = states()
    response = requests.post(f"{ORDER}/orders", json={
        "product_id": 1, "quantity": quantity, "user_id": 1, "amount": amount,
    }, timeout=10)
    order = response.json()
    check(isinstance(order, dict) and "transaction_id" in order,
          f"{name} unexpected HTTP {response.status_code}: {response.text}")
    tx = order["transaction_id"]
    after = states()
    prefix = f"{name} tx={tx}"
    emit(f"{prefix} NEW quantity={quantity} amount={amount}")
    emit(f"{prefix} BEFORE {json.dumps(before, sort_keys=True)}")
    decision = "COMMIT" if expected_votes == ("YES", "YES") else "ABORT"
    for service, vote, key, reserved in zip(
        ("catalog", "payment"), expected_votes, ("stock", "balance"), (quantity, amount)
    ):
        reply = order["prepare"][service]
        emit(f"{prefix} PREPARE {service} {json.dumps(reply, sort_keys=True)}")
        check(reply["transaction_id"] == tx and reply["vote"] == vote, f"{prefix} wrong vote")
        check(reply["state"][key] == before[service][key], f"{prefix} PREPARE changed {key}")
        check(reply["state"]["reserved"] == (reserved if vote == "YES" else 0),
              f"{prefix} wrong reservation")
    emit(f"{prefix} DECISION {order['decision']} order_status={order['status']} HTTP={response.status_code}")
    for service, reply in order["acknowledgements"].items():
        emit(f"{prefix} ACK {service} {json.dumps(reply, sort_keys=True)}")
        check(reply["transaction_id"] == tx and reply["decision"] == decision,
              f"{prefix} wrong acknowledgement")
    emit(f"{prefix} AFTER {json.dumps(after, sort_keys=True)}")
    check((before["catalog"]["stock"], before["payment"]["balance"]) == opening,
          f"{prefix} wrong opening state")
    check((after["catalog"]["stock"], after["payment"]["balance"]) == closing,
          f"{prefix} wrong closing state")
    check(all(state["reserved"] == 0 for state in after.values()), f"{prefix} leaked reservation")
    check(order["decision"] == decision and
          (response.status_code, order["status"]) ==
          ((201, "COMMITTED") if decision == "COMMIT" else (409, "ABORTED")),
          f"{prefix} wrong order outcome")
    check(read(f"{ORDER}/orders/{tx}") == order, f"{prefix} wrong saved order")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="use three already running fresh services")
    parser.add_argument("--log", type=Path, help="save the combined experiment output")
    args = parser.parse_args()
    with ExitStack() as stack:
        for service, url in SERVICES.items():
            process = None
            if not args.live:
                process = subprocess.Popen(
                    [sys.executable, str(ROOT / f"{service}_service.py")],
                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                )
                stack.callback(stop, process)
            wait_for_service(service, url, process)

        initial = states()
        check(initial["catalog"]["stock"] == 10 and initial["payment"]["balance"] == 50000
              and all(state["reserved"] == 0 for state in initial.values()),
              "Start fresh services before running the demo")
        log = stack.enter_context(args.log.open("w", encoding="utf-8")) if args.log else None

        def emit(line):
            print(line)
            if log is not None:
                print(line, file=log)

        experiment(emit, "1-success", 2, 20000, ("YES", "YES"), (10, 50000), (8, 30000))
        experiment(emit, "2-no-stock", 20, 20000, ("NO", "YES"), (8, 30000), (8, 30000))
        experiment(emit, "3-no-money", 1, 60000, ("YES", "NO"), (8, 30000), (8, 30000))
        emit("PASS all three scenarios")


if __name__ == "__main__":
    main()
