"""Remove everything whose product code starts with a prefix, for example after a load test:

python tools/remove_test_rows.py JMT-
"""
import re
import sys

from warehouse_db import psql

TABLES = [("orders", "orders"), ("inventory", "stock_movements"), ("inventory", "inventory"), ("transactions", "transactions")]


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"[A-Za-z0-9-]{3,}", sys.argv[1]):
        sys.exit("Give one prefix of at least three letters, digits or dashes, for example JMT-")
    for database, table in TABLES:
        print(f"{table}: {psql(database, '-c', f'''DELETE FROM {table} WHERE product_code LIKE '{sys.argv[1]}%' ''')}")


if __name__ == "__main__":
    main()
