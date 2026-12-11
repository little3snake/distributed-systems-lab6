from participant import create_participant

app = create_participant(
    "catalog", "products", {"id": 1, "name": "Laptop", "stock": 10, "price": 10000},
    "product_id", "quantity", "stock",
)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001)
