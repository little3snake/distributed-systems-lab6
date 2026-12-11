from participant import create_participant

app = create_participant(
    "payment", "accounts", {"id": 1, "balance": 50000},
    "user_id", "amount", "balance",
)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5004)
