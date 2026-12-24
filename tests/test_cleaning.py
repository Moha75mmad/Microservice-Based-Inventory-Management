"""Unit tests: data cleansing and the retail import rules (no services needed)."""
import io
import sys

import pandas as pd
import pytest

sys.path.insert(0, "/backend/load_online_retail_service")
from cleaning import clean_products, read_table, split_retail  # noqa: E402


def frame(*rows):
    return pd.DataFrame(rows, columns=["product_code", "name", "category", "quantity", "price"], dtype=object)


def test_valid_rows_are_kept_and_normalised():
    df, skipped = clean_products(frame([" A1 ", "Blue   box", None, " 1,250 ", "$3.50"]))
    assert df.to_dict("records") == [
        {"product_code": "A1", "name": "Blue box", "category": "Unknown", "quantity": 1250, "price": 3.5}]
    assert skipped == {"missing": 0, "invalid": 0, "duplicate": 0}


@pytest.mark.parametrize("row,reason", [
    ([None, "n", "c", "1", "1"], "missing"),
    (["  ", "n", "c", "1", "1"], "missing"),
    (["A", None, "c", "1", "1"], "missing"),
    (["A", "n", "c", None, "1"], "missing"),
    (["A", "n", "c", "1", " "], "missing"),
    (["A", "n", "c", "ten", "1"], "invalid"),
    (["A", "n", "c", "-1", "1"], "invalid"),
    (["A", "n", "c", "1.5", "1"], "invalid"),
    (["A", "n", "c", "1", "-2"], "invalid"),
    (["A", "n", "c", "99999999999", "1"], "invalid"),
])
def test_bad_rows_are_counted_once(row, reason):
    df, skipped = clean_products(frame(row, ["OK", "good", "c", "1", "1"]))
    assert list(df["product_code"]) == ["OK"]
    assert skipped == {**{"missing": 0, "invalid": 0, "duplicate": 0}, reason: 1}


def test_first_duplicate_wins():
    df, skipped = clean_products(frame(["A", "first", "c", "1", "1"], ["A ", "second", "c", "2", "1"]))
    assert list(df["name"]) == ["first"] and skipped["duplicate"] == 1


def test_other_column_names_and_missing_column():
    df, _ = clean_products(pd.DataFrame({"StockCode": ["1"], "Description": ["d"], "Qty": ["2"], "Unit Price": ["3"]}))
    assert df.loc[0, "quantity"] == 2 and df.loc[0, "price"] == 3
    with pytest.raises(ValueError, match="price"):
        clean_products(pd.DataFrame({"sku": ["1"], "name": ["d"], "quantity": ["2"]}))


def test_leading_zeros_survive_in_both_formats():
    assert read_table("a.CSV", b"product_code,name\n00123,x\n").iloc[0, 0] == "00123"
    buffer = io.BytesIO()
    pd.DataFrame({"product_code": ["00123"]}).to_excel(buffer, index=False)
    assert read_table("a.xlsx", buffer.getvalue()).iloc[0, 0] == "00123"
    with pytest.raises(ValueError):
        read_table("a.pdf", b"")


def retail(*rows):
    return pd.DataFrame(rows, columns=["StockCode", "Description", "Quantity", "UnitPrice", "CustomerID"])


def test_retail_codes_become_one_product_each():
    lamp = [85123, "Lamp", 6, 2.5, 17850.0]
    df = retail(lamp, lamp, ["71053", None, 4, 3.0, 17850.0], ["POST", "Postage", 1, 1.0, None], ["OLD", "Known", 9, 1.0, 12000.0],
                [" 85123 ", "Lamp again", 10, 9.9, 13047.0], ["15056bl", None, 2, 1.0, None], ["15056BL", "Parasol", 3, 1.0, None])
    items, orders, tx, skipped = split_retail(df, {"OLD"}, "2025-01-01 00:00:00")
    assert skipped == {"duplicate": 1, "invalid": 0, "existing": 1}
    assert items.set_index("product_code")[["name", "quantity", "price"]].T.to_dict("list") == {
        "85123": ["Lamp", 0, 2.5],            # 6 + 10 received, both ordered
        "71053": ["Unknown", 4, 3.0], "POST": ["Postage", 1, 1.0], "15056BL": ["Parasol", 5, 1.0]}
    assert list(orders["customer_name"]) == ["Customer 17850", "Customer 13047"]
    assert len(tx) == 6 + len(orders)          # every remaining row is a transaction
    per_code = tx.groupby("product_code")["change"].sum()
    assert all(per_code[r.product_code] == r.quantity for r in items.itertuples())


@pytest.mark.parametrize("row", [["C1", "Return", -2, 1.0, 13047.0], ["C1", "Nothing", 0, 1.0, None], ["C1", "Bad price", 1, -1.0, None],
                                 ["C1", "Half", 1.5, 1.0, None], ["C1", "No number", None, 1.0, None], [None, "No code", 1, 1.0, None],
                                 ["  ", "Blank code", 1, 1.0, None]])
def test_unusable_retail_rows_are_left_out(row):
    items, orders, tx, skipped = split_retail(retail(row, ["OK", "Good", 1, 1.0, None]), set(), "t")
    assert list(items["product_code"]) == ["OK"] and orders.empty and len(tx) == 1 and skipped["invalid"] == 1


def test_retail_stock_never_goes_negative():
    """Many customers whose first purchase is the same product."""
    df = retail(*[["A", "Lamp", n, 1.0, 1000.0 + n] for n in range(1, 40)], ["A", "Lamp", 7, 1.0, 1001.0])
    items, orders, _, _ = split_retail(df, set(), "t")
    assert len(items) == 1 and len(orders) == 39 and items.loc[0, "quantity"] == 7


def test_retail_with_nothing_new():
    items, orders, tx, skipped = split_retail(retail(["A", "Lamp", 1, 1.0, 1.0]), {"A"}, "t")
    assert items.empty and orders.empty and tx.empty and skipped["existing"] == 1
