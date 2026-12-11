from threading import Lock

from flask import Flask, jsonify, request


def create_participant(service, resource, initial, identifier, units, value):
    app = Flask(service)
    lock = Lock()
    records = {initial["id"]: initial.copy()}
    reservations = {}
    decisions = {}

    def snapshot(resource_id):
        record = records.get(resource_id)
        if record is None:
            return None
        reserved = sum(amount for key, amount in reservations.values() if key == resource_id)
        return {**record, "reserved": reserved, "available": record[value] - reserved}

    @app.get("/health")
    def health():
        return jsonify(service=service, status="ok")

    # for catalog
    @app.get(f"/{resource}/<int:resource_id>")
    def read(resource_id):
        with lock:
            state = snapshot(resource_id)
        if state is None:
            return jsonify(error="Resource not found"), 404
        return jsonify(state)

    @app.post("/prepare")
    def prepare():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Expected a JSON object"), 400
        tx = data.get("transaction_id")
        key, amount = data.get(identifier), data.get(units)
        if not isinstance(tx, str) or not tx.strip() or any(
            type(number) is not int or number < 1 for number in (key, amount)
        ):
            return jsonify(error="Expected a transaction ID and positive integer resource values"), 400

        with lock:
            # if tx is done
            if tx in decisions:
                return jsonify(error="Transaction already decided"), 409
            state = snapshot(key)
            # if we have res on this tx
            if tx in reservations:
                # if smth wrong
                if reservations[tx] != (key, amount):
                    return jsonify(error="Conflicting reservation"), 409
                vote, reason = "YES", "already reserved"
            elif state is None:
                vote, reason = "NO", "resource not found"
            elif amount > state["available"]:
                vote, reason = "NO", f"insufficient {value}"
            else:
                reservations[tx] = (key, amount)
                vote, reason = "YES", "reserved"
            state = snapshot(key)
            print(f"[{service}] tx={tx} PREPARE {vote} ({reason}) state={state}", flush=True)
            return jsonify(transaction_id=tx, vote=vote, reason=reason, state=state)

    @app.post("/commit", defaults={"decision": "COMMIT"})
    @app.post("/abort", defaults={"decision": "ABORT"})
    def decide(decision):
        # tx - transaction id
        data = request.get_json(silent=True)
        tx = data.get("transaction_id") if isinstance(data, dict) else None
        if not isinstance(tx, str) or not tx.strip():
            return jsonify(error="Expected a transaction ID"), 400

        with lock:
            previous = decisions.get(tx)
            # if tx is done
            if previous is not None:
                if previous["decision"] != decision:
                    return jsonify(error="Conflicting decision"), 409
                return jsonify(previous)
            reservation = reservations.get(tx)
            if reservation is None and decision == "COMMIT":
                return jsonify(error="No reservation to commit"), 409
            state = None
            if reservation is not None:
                key, amount = reservations.pop(tx)
                if decision == "COMMIT":
                    records[key][value] -= amount
                state = snapshot(key)
            result = dict(transaction_id=tx, decision=decision, state=state)
            decisions[tx] = result
            print(f"[{service}] tx={tx} {decision} state={state}", flush=True)
            return jsonify(result)

    return app
