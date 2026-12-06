# run with: python -m pytest -q
import copy
import sys
from pathlib import Path

import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import CONFIG  # noqa: E402
from update_catalogue import run  # noqa: E402

PRODUCTS = [
    ["product_id", "parent_product_name", "child_product_name", "item_code", "price", "mrp_price", "stock",
     "quantity", "unit", "type", "Category", "Sub-category", "Brand", "Status"],
    ["1", "Palak / Spinach - Natural", "-", "S1", 29, 30, 10, 1, "Bundle", "simple_product", "Veggies & Fruits", "V", "Sudh Desi", "Enabled"],
    ["2", "Malbar Spinach - Natural", "-", "S2", 26, 29, 5, 1, "Bundle", "simple_product", "Veggies & Fruits", "V", "Sudh Desi", "Enabled"],
    ["3", "Tomato Desi - Natural", "आधा किलो", "S3", 30, 35, 4, 500, "gm", "child_product", "Veggies & Fruits", "V", "Sudh Desi", "Enabled"],
    ["4", "Tomato Desi - Natural", "एक किलो", "S4", 55, 60, None, 1, "kg", "child_product", "Veggies & Fruits", "V", "Sudh Desi", "Enabled"],
    ["5", "Carrot Ooty - Natural", "आधा किलो", "S5", 40, 45, 7, 500, "gm", "child_product", "Veggies & Fruits", "V", "Sudh Desi", "Enabled"],
]
FARMER_COLS = ["Product name", "Product Category", "Ordered Quantity", "Delivered Qnty", "Unit", "Cost Price",
               "Pack Size", "Count of Pack", "Sale Price", "MRP"]


def _write(rows, path, sheet):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    wb.save(path)


def _run(tmp_path: Path, farmer_rows, **cfg_over):
    p, f = tmp_path / "products.xls", tmp_path / "farmer.xls"   # .xls name but xlsx inside, same as the real files
    _write(PRODUCTS, p, "Products")
    _write([FARMER_COLS] + farmer_rows, f, "Product Orders")
    cfg = copy.deepcopy(CONFIG)
    cfg.update(cfg_over)
    run(p, f, tmp_path / "out", cfg)
    upd = pd.read_excel(tmp_path / "out" / "products - Updated.xlsx")
    rep = pd.read_excel(tmp_path / "out" / "Match Report.xlsx", sheet_name=None)
    return upd.set_index("product_id"), rep


def test_typos_word_order_hindi_names_and_pack_size(tmp_path):
    upd, rep = _run(tmp_path, [
        ["palak", "Leafy", 5, 5, "Bundle", 20, 1, 5, 31, 32],            # Hindi synonym
        ["Desi Tamatar", "Veg", 2, 2, "kg", 25, 1, 2, 58, 62],           # word order + Hindi, 1 kg variant
        ["Carot Ooty", "Veg", 1, 1, "kg", 30, 0.5, 2, 42, 45],           # misspelling, 500 g variant
    ])
    assert (upd.at[1, "price"], upd.at[1, "mrp_price"], upd.at[1, "stock"]) == (31, 32, 15)
    assert upd.at[2, "price"] == 26                                      # Malabar spinach untouched
    assert (upd.at[4, "price"], upd.at[4, "stock"]) == (58, 2)           # blank stock treated as 0
    assert upd.at[3, "price"] == 30                                      # 500 g tomato untouched
    assert (upd.at[5, "price"], upd.at[5, "stock"]) == (42, 8)


def test_missing_values_unknown_items_and_review(tmp_path):
    upd, rep = _run(tmp_path, [
        ["Palak", "Leafy", 5, 5, "Bundle", 20, 1, 5, None, 33],          # missing sale price -> keep old
        ["Dragon Fruit", "Fruit", 1, 1, "kg", 90, 1, 1, 120, 130],       # not in catalogue
        ["Tomato", "Veg", 1, 1, "kg", 25, 0.25, 4, 20, 22],              # no 250 g variant -> review
        [None, "Veg", 1, 1, "kg", 1, 1, 1, 1, 1],                        # blank row
    ])
    assert (upd.at[1, "price"], upd.at[1, "mrp_price"]) == (29, 33)
    assert "Dragon Fruit" in rep["Unmatched"]["Farmer product"].tolist()
    assert "Tomato" in rep["Needs Review"]["Farmer product"].tolist()
    assert upd.at[3, "price"] == 30 and upd.at[4, "price"] == 55
    assert any("Sale Price missing" in s for s in rep["Data Issues"]["Issue"])


def test_stock_from_pack_count(tmp_path):
    upd, _ = _run(tmp_path, [["Carrot Ooty", "Veg", 1, 1, "kg", 30, 0.5, 2, 42, 45]], stock_source="packs")
    assert upd.at[5, "stock"] == 9
