from threading import Lock
from uuid import uuid4

from flask import Flask, jsonify, request
import requests

app = Flask(__name__)
orders = {}
orders_lock = Lock()
participants = {
    "catalog": ("http://127.0.0.1:5001", ("product_id", "quantity")),
    "payment": ("http://127.0.0.1:5004", ("user_id", "amount")),
}


def send(service, phase, tx, fields, expected_field, expected_values):
    url, _ = participants[service]
    try:
        response = requests.post(f"{url}/{phase}", json={"transaction_id": tx, **fields}, timeout=2)
        response.raise_for_status()
        result = response.json()
        if (not isinstance(result, dict) or result.get("transaction_id") != tx
                or result.get(expected_field) not in expected_values):
            raise ValueError("Unexpected participant response")
        return result
    except (requests.RequestException, ValueError) as error:
        print(f"[orders] tx={tx} {phase.upper()} {service} error={error}", flush=True)
        return {"transaction_id": tx, "error": str(error)}


@app.get("/health")
def health():
    return jsonify(service="orders", status="ok")


@app.get("/orders/<transaction_id>")
def get_order(transaction_id):
    with orders_lock:
        order = orders.get(transaction_id)
    if order is None:
        return jsonify(error="Order not found"), 404
    return jsonify(order)


@app.post("/orders")
def create_order():
    # check valid data
    data = request.get_json(silent=True)
    fields = ("product_id", "quantity", "user_id", "amount")
    if not isinstance(data, dict) or any(
        type(data.get(field)) is not int or data[field] < 1 for field in fields
    ):
        return jsonify(error="Expected positive integer product_id, quantity, user_id and amount"), 400

    # generate transaction id
    tx = uuid4().hex
    order = {"transaction_id": tx, **{field: data[field] for field in fields}, "status": "NEW"}
    with orders_lock:
        orders[tx] = order
    print(f"[orders] tx={tx} NEW", flush=True)

    # call prepare
    votes = {}
    for service, (_, service_fields) in participants.items():
        payload = {field: order[field] for field in service_fields}
        votes[service] = send(service, "prepare", tx, payload, "vote", ("YES", "NO"))

    # do decision: commit if yes yes
    decision = "COMMIT" if all(reply.get("vote") == "YES" for reply in votes.values()) else "ABORT"
    print(f"[orders] tx={tx} decision={decision}", flush=True)
    # send decision to participants
    acknowledgements = {
        service: send(service, decision.lower(), tx, {}, "decision", (decision,))
        for service in participants
    }
    acknowledged = all("error" not in reply for reply in acknowledgements.values())
    status = {"COMMIT": "COMMITTED", "ABORT": "ABORTED"}[decision]
    if not acknowledged:
        status = "DECISION_UNCONFIRMED"
    result = {**order, "status": status, "decision": decision, "prepare": votes,
              "acknowledgements": acknowledgements}
    with orders_lock:
        orders[tx] = result
    print(f"[orders] tx={tx} {status}", flush=True)
    if not acknowledged or any("error" in reply for reply in votes.values()):
        return jsonify(result), 503
    return jsonify(result), 201 if decision == "COMMIT" else 409


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5003)
