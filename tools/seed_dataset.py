"""Build a large SYNTHETIC warehouse dataset and load it into PostgreSQL.

    python tools/seed_dataset.py                 # default size
    python tools/seed_dataset.py --transactions 50000 --products 1000
    python tools/seed_dataset.py --no-load       # only write the CSV files

The data is a simulated year of stock movements, so it is consistent: every
order has a matching transaction, stock never goes below zero, and each
product's quantity equals the sum of its transactions.
It is generated data for testing, not real sales and not the Online Retail set.
"""
import argparse
import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

from warehouse_db import psql

OUT = Path(__file__).resolve().parent.parent / "data"

# category: (code prefix, products, variants, price range)
CATALOG = {
    "Fasteners": ("FST", ["Hex bolt", "Wood screw", "Lock nut", "Flat washer", "Anchor bolt"], ["M4", "M6", "M8", "M10", "M12", "M16"], (0.05, 4)),
    "Packing": ("PCK", ["Carton box", "Packing tape", "Stretch film", "Bubble wrap", "Mailing bag"], ["small", "medium", "large", "extra large"], (0.3, 25)),
    "Handling": ("HND", ["Euro pallet", "Hand truck", "Pallet jack", "Roll cage", "Lifting strap"], ["250 kg", "500 kg", "1000 kg", "2000 kg"], (9, 480)),
    "Safety": ("SAF", ["Work gloves", "Hard hat", "Safety vest", "Ear defenders", "Safety boots"], ["S", "M", "L", "XL"], (2, 90)),
    "Electrical": ("ELC", ["Power cable", "LED tube", "Circuit breaker", "Junction box", "Extension lead"], ["10 A", "16 A", "25 A", "32 A"], (1.5, 120)),
    "Tools": ("TLS", ["Claw hammer", "Socket set", "Torque wrench", "Utility knife", "Drill bit set"], ["compact", "standard", "heavy duty"], (3, 210)),
    "Plumbing": ("PLB", ["Copper pipe", "Ball valve", "Elbow joint", "Hose clamp", "Pipe seal"], ["15 mm", "22 mm", "28 mm", "35 mm"], (0.4, 38)),
    "Cleaning": ("CLN", ["Floor cleaner", "Microfibre cloth", "Push broom", "Refuse sack", "Hand soap"], ["1 L", "5 L", "10 L", "bulk"], (0.8, 45)),
    "Storage": ("STO", ["Shelf bin", "Steel rack", "Stacking crate", "Label holder", "Drawer unit"], ["narrow", "standard", "wide", "deep"], (1, 340)),
    "Office": ("OFC", ["Copy paper", "Barcode labels", "Thermal roll", "Marker pen", "Clipboard"], ["A4", "A5", "A6", "pack of 10"], (0.6, 32)),
}
FINISH = ["steel", "zinc", "grey", "blue", "black", "yellow", "green", "white", "red", "clear"]
FIRST = ["Northgate", "Harbour", "Oakfield", "Silverline", "Redwood", "Summit", "Lakeside", "Ironbridge", "Westmoor", "Bluestone",
         "Eastgate", "Maple", "Granite", "Riverside", "Falcon", "Kingsway", "Orchard", "Meridian", "Pinecrest", "Beacon"]
LAST = ["Supplies", "Logistics", "Trading", "Builders", "Hardware", "Retail", "Workshop", "Services", "Distribution", "Stores"]
CITY = ["North", "South", "East", "West", "Central"]


def simulate(n_products, n_transactions, days, seed):
    rng = random.Random(seed)
    cats = list(CATALOG.items())
    products = []
    for i in range(n_products):
        category, (prefix, kinds, variants, (low, high)) = rng.choice(cats)
        products.append({
            "code": f"{prefix}-{i + 1:05d}",
            "name": f"{rng.choice(kinds)} {rng.choice(variants)}, {rng.choice(FINISH)}",
            "category": category,
            "price": round(low * (high / low) ** rng.random(), 2),
            "stock": 0,
        })
    customers = [f"{a} {b} {c}" for a in FIRST for b in LAST for c in CITY]

    end = datetime.now().replace(microsecond=0)
    start = end - timedelta(days=days)
    transactions, orders = [], []

    def move(p, change, kind, when):
        p["stock"] += change
        transactions.append((p["code"], change, kind, when.strftime("%Y-%m-%d %H:%M:%S")))

    def order(p, qty, when):
        age = (end - when).days
        status = "Pending" if age < 3 else "Shipped" if age < 10 else "Delivered"
        orders.append((rng.choice(customers), p["code"], qty, status))
        move(p, -qty, "Add Order", when)

    for p in products:
        move(p, rng.randint(40, 400), "Add Inventory", start)

    # About 4% of products sell out by the end, so there are alerts to look at.
    selling_out = rng.sample(products, max(1, n_products // 25))
    steps = max(0, n_transactions - n_products - len(selling_out))
    span = days * 86400
    # A few products are popular and most are not.
    weights = [rng.paretovariate(1.6) for _ in products]
    for k, p in enumerate(rng.choices(products, weights, k=steps)):
        when = start + timedelta(seconds=int(span * (k + 1) / (steps + 2)))
        roll = rng.random()
        if p["stock"] < 30:
            move(p, rng.randint(80, 500), "Restock", when)
        elif roll < 0.90:
            order(p, min(p["stock"], int(rng.triangular(1, 40, 4))), when)
        elif roll < 0.95:
            move(p, rng.randint(1, 5), "Return", when)
        elif roll < 0.98:
            move(p, -rng.randint(1, 4), "Damaged", when)
        else:
            move(p, rng.choice([-3, -2, -1, 1, 2, 3]), "Stock count", when)
    for p in selling_out:
        left = rng.choice([0, 0, 1])
        if p["stock"] > left:
            order(p, p["stock"] - left, end)
    return products, orders, transactions


def write_csv(name, rows):
    path = OUT / f"{name}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)
    print(f"  {path}  {len(rows):,} rows, {path.stat().st_size / 1e6:.1f} MB")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--products", type=int, default=5_000)
    ap.add_argument("--transactions", type=int, default=100_000)
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-load", action="store_true", help="only write the CSV files")
    a = ap.parse_args()
    if a.products < 1 or a.transactions < a.products:
        sys.exit("--transactions must be at least --products, and --products at least 1.")

    if not a.no_load:
        found = sum(int(psql(name, "-Atc", f"select count(*) from {name}")) for name in ("inventory", "orders", "transactions"))
        if found:
            sys.exit(f"The databases already hold {found:,} rows. Clear them first (Data tools > Clear all data).")

    products, orders, transactions = simulate(a.products, a.transactions, a.days, a.seed)
    OUT.mkdir(exist_ok=True)
    (OUT / ".gitignore").write_text("*\n")  # generated files stay out of git
    print("Dataset written:")
    files = {
        "inventory(product_code,name,category,quantity,price)":
            write_csv("inventory", [(p["code"], p["name"], p["category"], p["stock"], p["price"]) for p in products]),
        "orders(customer_name,product_code,quantity,status)": write_csv("orders", orders),
        "transactions(product_code,change,transaction_type,timestamp)": write_csv("transactions", transactions),
    }
    if a.no_load:
        return
    for target, path in files.items():
        with path.open("rb") as f:
            name = target.split("(")[0]
            print(" ", name, psql(name, "-c", f"COPY {target} FROM STDIN WITH (FORMAT csv)", stdin=f))
    print("Loaded into PostgreSQL.")


if __name__ == "__main__":
    main()
