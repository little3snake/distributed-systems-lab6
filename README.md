# Laboratory Work 6 — Coordinated Order Creation

## Run

From the repository root in PowerShell:

```powershell
cd lab6
python -m pip install -r requirements.txt
python demo.py
```

For Postman, run each command from `lab6` in its own terminal.

| Service | Port | Command |
| --- | ---: | --- |
| Catalog | 5001 | `python catalog_service.py` |
| Order | 5003 | `python orders_service.py` |
| Payment | 5004 | `python payment_service.py` |

Send the three requests below to `POST http://127.0.0.1:5003/orders` as JSON.
Restart the services to reset state.

## Results

PREPARE reserves resources. Two YES votes trigger COMMIT. Any NO triggers ABORT
and releases reservations.

| Scenario | Catalog / Payment | Decision | HTTP | Stock | Balance | Reservation applied or released |
| --- | --- | --- | --- | ---: | ---: | --- |
| Success | YES / YES | COMMIT | 201 | 10 → 8 | 50000 → 30000 | Applied 2 units and 20000 |
| Insufficient stock | NO / YES | ABORT | 409 | 8 → 8 | 30000 → 30000 | Released 20000 |
| Insufficient balance | YES / NO | ABORT | 409 | 8 → 8 | 30000 → 30000 | Released 1 unit |

All three transactions end with zero reservations. [Combined automated log](experiments.log)

## Postman

### Initial state

![Catalog stock 10](screenshots/01-initial-stock.png)
![Payment balance 50000](screenshots/02-initial-balance.png)

### COMMIT

`4757f07760fa49d5ad5676a5d77430fc`

```json
{"product_id": 1, "quantity": 2, "user_id": 1, "amount": 20000}
```

PREPARE left stock at 10 and balance at 50000.

![Successful order](screenshots/03-successful-order.png)
![Stock 8 after COMMIT](screenshots/04-stock-after-commit.png)

### ABORT — insufficient stock

`97c25323e3d341dc83707f5d5b42e4d5`

```json
{"product_id": 1, "quantity": 20, "user_id": 1, "amount": 20000}
```

![Stock rejection and Payment release](screenshots/05-insufficient-stock.png)

### ABORT — insufficient balance

`3e95b07a742246039c3d552235dca165`

```json
{"product_id": 1, "quantity": 1, "user_id": 1, "amount": 60000}
```

![Balance rejection and Catalog release](screenshots/06-insufficient-balance.png)
