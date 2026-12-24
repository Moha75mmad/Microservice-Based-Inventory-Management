import io

import pandas as pd

# Common names of each column in different files
COLUMNS = {
    "product_code": ["product_code", "productcode", "stockcode", "sku", "code", "barcode"],
    "name": ["name", "product_name", "productname", "description"],
    "category": ["category"],
    "quantity": ["quantity", "qty", "stock"],
    "price": ["price", "unitprice", "unit_price"],
}
REQUIRED = ["product_code", "name", "quantity", "price"]
MAX_INT = 2_147_483_647


def read_table(filename, content):
    """Reads a CSV or Excel file as text, so leading zeros in codes are not lost"""
    if (filename or "").lower().endswith((".xlsx", ".xlsm")):
        return pd.read_excel(io.BytesIO(content), dtype=str)
    if (filename or "").lower().endswith(".csv"):
        try:
            return pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig")
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(content), dtype=str, encoding="cp1252", encoding_errors="replace")
    raise ValueError("Only .csv and .xlsx files are supported.")


def normalize_columns(df):
    """Renames the columns to the standard names"""
    found = {str(c).strip().lower().replace(" ", "_"): c for c in df.columns}
    result = pd.DataFrame(index=df.index)
    for target, names in COLUMNS.items():
        source = next((found[n] for n in names if n in found), None)
        if source is not None:
            result[target] = df[source]
        elif target in REQUIRED:
            raise ValueError(f"The file has no '{target}' column. Needed: {', '.join(REQUIRED)}.")
        else:
            result[target] = None
    return result


def to_number(column):
    """Turns text such as ' 1,250 ' or '$3.50' into a number. An invalid value becomes NaN"""
    text = column.astype("string").str.strip().str.replace(r"^[$£€]|,", "", regex=True)
    return pd.to_numeric(text, errors="coerce").astype("float64")


def clean_products(df):
    """Cleaning: missing values, wrong formats and repeated rows.

    Returns the good products and the number of rows left out for each reason.
    """
    df = normalize_columns(df)
    for column in ("product_code", "name", "category"):
        df[column] = df[column].astype("string").str.strip().str.replace(r"\s+", " ", regex=True).replace("", pd.NA)
    raw_quantity, raw_price = df["quantity"], df["price"]
    df["quantity"], df["price"] = to_number(raw_quantity), to_number(raw_price)
    df["category"] = df["category"].fillna("Unknown")

    blank = lambda column: column.isna() | (column.astype("string").str.strip() == "").fillna(True)
    missing = df["product_code"].isna() | df["name"].isna() | blank(raw_quantity) | blank(raw_price)
    valid = df["quantity"].between(0, MAX_INT) & (df["quantity"] % 1 == 0) & df["price"].between(0, 1e12)
    invalid = ~missing & ~valid
    good = df[~missing & ~invalid]
    # Repeated code: the first row is kept
    unique = good.drop_duplicates("product_code", keep="first")
    unique = unique.astype({"quantity": "int64"}).reset_index(drop=True)
    return unique, {
        "missing": int(missing.sum()),
        "invalid": int(invalid.sum()),
        "duplicate": int(len(good) - len(unique)),
    }


def split_retail(df, existing_codes, timestamp):
    """Turns the rows of the Online Retail dataset into products, orders and transactions.

    - Exact repeats, returns (zero or negative quantities) and invalid rows are left out.
    - Each code becomes one product, even if it appears in thousands of rows or in different upper and lower case.
    - Each row is an incoming transaction and each customer's first purchase is an order. The stock equals the sum of these transactions.
    """
    unique = df.drop_duplicates()
    rows = pd.DataFrame({
        "product_code": unique["StockCode"].astype("string").str.strip().str.upper(),
        "name": unique["Description"].astype("string").str.strip().replace("", pd.NA),
        "quantity": pd.to_numeric(unique["Quantity"], errors="coerce"),
        "price": pd.to_numeric(unique["UnitPrice"], errors="coerce"),
        "customer": pd.to_numeric(unique["CustomerID"], errors="coerce"),
    })
    valid = (rows["product_code"].fillna("") != "") & (rows["quantity"] > 0) & (rows["quantity"] % 1 == 0) & (rows["price"] >= 0)
    good = rows[valid].astype({"quantity": "int64"})
    known = good["product_code"].isin(existing_codes)
    rows = good[~known].reset_index(drop=True)

    first = rows[rows["customer"].notna() & ~rows["customer"].duplicated()]
    orders = pd.DataFrame({
        "customer_name": "Customer " + first["customer"].astype("int64").astype(str),
        "product_code": first["product_code"],
        "quantity": first["quantity"],
        "status": "Pending",
    })
    added = pd.DataFrame({
        "product_code": rows["product_code"], "change": rows["quantity"],
        "transaction_type": "Add Inventory", "timestamp": timestamp,
    })
    sold = pd.DataFrame({
        "product_code": first["product_code"], "change": -first["quantity"],
        "transaction_type": "Add Order", "timestamp": timestamp,
    })
    # Name and price: the first value available for that code
    items = rows.groupby("product_code", sort=False).agg(name=("name", "first"), quantity=("quantity", "sum"), price=("price", "first")).reset_index()
    items["quantity"] -= items["product_code"].map(first.groupby("product_code")["quantity"].sum()).fillna(0).astype("int64")
    items["name"] = items["name"].fillna("Unknown")
    items.insert(2, "category", "Unknown")
    skipped = {"duplicate": len(df) - len(unique), "invalid": int((~valid).sum()), "existing": int(known.sum())}
    return items, orders, pd.concat([added, sold], ignore_index=True), skipped
