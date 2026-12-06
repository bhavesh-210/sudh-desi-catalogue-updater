"""Update the Sudh Desi product catalogue from a farmer delivery sheet.

    python update_catalogue.py --products "Product Details XL.xls" --farmer "Farmer Extract XL.xls"

For every farmer item that matches a catalogue product:
    Sale Price -> overwrites price
    MRP        -> overwrites mrp_price
    Delivered  -> added to stock

Only those three cells are changed, the rest of the workbook is saved as it was.
Anything unclear goes into "Match Report.xlsx" instead of being guessed.
"""
import argparse
import copy
import io
import json
import sys
from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Font

from config import CONFIG
from matching import is_number, match_all


def read_sheet(data):
    # the given files are actually .xlsx even though they end in .xls,
    # so read from bytes and let openpyxl figure it out
    df = pd.read_excel(io.BytesIO(data), sheet_name=0)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def check_columns(df, cols, which):
    missing = [c for c in cols.values() if c not in df.columns]
    if missing:
        sys.exit(f"{which} file is missing columns: {missing}")


def check_farmer_row(f, fc, stock_source):
    """Pick the values to apply from one farmer row and note any problems."""
    values, problems = {}, []
    sp, mrp = f[fc["sale_price"]], f[fc["mrp"]]

    if is_number(sp) and float(sp) > 0:
        values["price"] = float(sp)
    else:
        problems.append(f"Sale Price missing or invalid ({sp!r}), kept old price")
    if is_number(mrp) and float(mrp) > 0:
        values["mrp"] = float(mrp)
    else:
        problems.append(f"MRP missing or invalid ({mrp!r}), kept old MRP")
    if "price" in values and "mrp" in values and values["price"] > values["mrp"]:
        problems.append(f"Sale Price {sp} is higher than MRP {mrp}, please check")

    qty_col = fc["delivered"] if stock_source == "delivered" else fc["pack_count"]
    qty = f[qty_col]
    if is_number(qty) and float(qty) >= 0:
        values["stock_add"] = float(qty)
    else:
        problems.append(f"{qty_col} missing or invalid ({qty!r}), stock not changed")

    ordered, delivered = f.get(fc["ordered"]), f[fc["delivered"]]
    if is_number(ordered) and is_number(delivered) and float(delivered) > float(ordered):
        problems.append(f"Delivered {delivered} is more than Ordered {ordered}")

    size, count = f[fc["pack_size"]], f[fc["pack_count"]]
    if is_number(size) and float(size) > 0 and is_number(delivered) and is_number(count):
        expected = float(delivered) / float(size)
        if abs(expected - float(count)) > 1e-6:
            problems.append(f"Count of Pack {count} doesn't match Delivered / Pack Size ({expected:g})")
    return values, problems


def tidy(x):
    # write 55 instead of 55.0
    return int(x) if float(x).is_integer() else round(float(x), 3)


def save_report(path, sheets):
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, rows in sheets.items():
            pd.DataFrame(rows or [{"Note": "(none)"}]).to_excel(xw, sheet_name=name, index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(12, width + 2), 70)
                for c in col:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
            for c in ws[1]:
                c.font = Font(bold=True)


def run(products_path, farmer_path, out_dir, cfg):
    pc, fc = cfg["product_columns"], cfg["farmer_columns"]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    product_bytes = Path(products_path).read_bytes()
    products = read_sheet(product_bytes)
    farmer = read_sheet(Path(farmer_path).read_bytes())
    check_columns(products, pc, "Product")
    check_columns(farmer, fc, "Farmer")

    results = match_all(products, farmer, cfg)

    # edit the original workbook in place so formatting and other columns stay the same
    wb = openpyxl.load_workbook(io.BytesIO(product_bytes))
    ws = wb.worksheets[0]
    header = {str(c.value).strip(): c.column for c in ws[1] if c.value is not None}
    col = {"price": header[pc["price"]], "mrp": header[pc["mrp"]], "stock": header[pc["stock"]]}

    updated, review, unmatched, issues = [], [], [], []
    used_by = {}

    for r in results:
        f = farmer.iloc[r["row"] - 2]
        values, problems = check_farmer_row(f, fc, cfg["stock_source"])
        issues += [{"Farmer row": r["row"], "Farmer product": r["name"], "Issue": p} for p in problems]

        if r["status"] == "REVIEW":
            review.append({"Farmer row": r["row"], "Farmer product": r["name"], "Why": r["reason"],
                           "Best score": r["score"], "Candidates": "\n".join(r["candidates"])})
            continue
        if r["status"] in ("UNMATCHED", "SKIPPED"):
            unmatched.append({"Farmer row": r["row"], "Farmer product": r["name"],
                              "Category": f[fc["category"]], "Reason": r["reason"]})
            continue

        i = r["index"]
        if i in used_by:
            issues.append({"Farmer row": r["row"], "Farmer product": r["name"],
                           "Issue": f"same catalogue product also matched '{used_by[i]}', stock added for both"})
        used_by[i] = r["name"]

        xl_row = i + 2
        old = {k: ws.cell(xl_row, c).value for k, c in col.items()}
        if "price" in values:
            ws.cell(xl_row, col["price"]).value = tidy(values["price"])
        if "mrp" in values:
            ws.cell(xl_row, col["mrp"]).value = tidy(values["mrp"])
        if "stock_add" in values:
            start = old["stock"]
            if not is_number(start):
                issues.append({"Farmer row": r["row"], "Farmer product": r["name"],
                               "Issue": f"existing stock was blank ({start!r}), counted as 0"})
                start = 0
            ws.cell(xl_row, col["stock"]).value = tidy(float(start) + values["stock_add"])
        new = {k: ws.cell(xl_row, c).value for k, c in col.items()}

        updated.append({
            "Farmer row": r["row"], "Farmer product": r["name"], "Catalogue row": xl_row,
            "product_id": products.at[i, pc["id"]], "Matched to": products.at[i, pc["parent"]],
            "Variant": str(products.at[i, pc["child"]]).strip(), "Score": r["score"], "Why": r["reason"],
            "Old price": old["price"], "New price": new["price"],
            "Old MRP": old["mrp"], "New MRP": new["mrp"],
            "Old stock": old["stock"], "Added": values.get("stock_add"), "New stock": new["stock"],
        })

    updated_file = out_dir / f"{Path(products_path).stem} - Updated.xlsx"
    wb.save(updated_file)

    summary = [
        {"": "Farmer rows", "Count": len(farmer)},
        {"": "Updated", "Count": len(updated)},
        {"": "Needs review (not updated)", "Count": len(review)},
        {"": "Unmatched / extra products (not updated)", "Count": len(unmatched)},
        {"": "Data issues", "Count": len(issues)},
        {"": "Stock taken from", "Count": "Delivered Qnty" if cfg["stock_source"] == "delivered" else "Count of Pack"},
    ]
    save_report(out_dir / "Match Report.xlsx", {
        "Summary": summary, "Updated": updated, "Needs Review": review,
        "Unmatched": unmatched, "Data Issues": issues,
    })

    print(f"updated {len(updated)}, review {len(review)}, unmatched {len(unmatched)}, issues {len(issues)}")
    print(f"-> {updated_file}")
    print(f"-> {out_dir / 'Match Report.xlsx'}")
    return {"updated": len(updated), "review": len(review), "unmatched": len(unmatched), "issues": len(issues)}


def main():
    ap = argparse.ArgumentParser(description="Update the product catalogue from a farmer delivery sheet")
    ap.add_argument("--products", required=True, help="Product Excel (catalogue)")
    ap.add_argument("--farmer", required=True, help="Farmer Extract Excel")
    ap.add_argument("--out-dir", default="output")
    ap.add_argument("--config", help="JSON file to override settings from config.py")
    ap.add_argument("--stock-source", choices=["delivered", "packs"],
                    help="add Delivered Qnty (default) or Count of Pack to stock")
    args = ap.parse_args()

    cfg = copy.deepcopy(CONFIG)
    if args.config:
        cfg.update(json.loads(Path(args.config).read_text()))
    if args.stock_source:
        cfg["stock_source"] = args.stock_source

    for p in (args.products, args.farmer):
        if not Path(p).exists():
            sys.exit(f"file not found: {p}")
    run(args.products, args.farmer, args.out_dir, cfg)


if __name__ == "__main__":
    main()
