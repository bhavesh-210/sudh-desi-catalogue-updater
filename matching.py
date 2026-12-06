"""Product matching between the farmer sheet and the catalogue.

Names in the two files don't line up exactly ("Palak" vs "Palak / Spinach - Natural",
"Papaya" vs "Papaya" sold as a ~1kg piece), so matching is done in three steps:

1. clean up the names (lowercase, drop hindi script, filler words, synonyms)
2. fuzzy score every catalogue product against the farmer name
3. pick the right pack-size variant of the best product
"""
import math
import re

from rapidfuzz import fuzz

WEIGHT = {"kg": 1000, "kgs": 1000, "gm": 1, "g": 1, "gms": 1, "gram": 1, "grams": 1}
VOLUME = {"ltr": 1000, "l": 1000, "litre": 1000, "liter": 1000, "ml": 1}
COUNT = {"piece": 1, "pc": 1, "pcs": 1, "nos": 1, "unit": 1}
BUNDLE = {"bundle": 1, "bunch": 1}
PUNNET = {"punnet": 1, "box": 1}

HINDI = re.compile(r"[ऀ-ॿ]+")
# promo notes in brackets, e.g. "(25 rs refund on glass jar return)"
PROMO = re.compile(r"\([^()]*?(refund|pre-order|discount)[^()]*\)")
RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*(kg|gm|g|grams?)\b", re.I)
SINGLE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|gm|g|grams?)\b", re.I)


def is_number(x):
    try:
        return x is not None and math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def unit_info(unit):
    """'kg' -> ('weight', 1000). Returns (None, 1) if we don't know the unit."""
    u = str(unit or "").strip().lower().rstrip(".")
    for kind, table in [("weight", WEIGHT), ("volume", VOLUME), ("count", COUNT),
                        ("bundle", BUNDLE), ("punnet", PUNNET)]:
        if u in table:
            return kind, table[u]
    return None, 1


def clean_name(text, cfg):
    """Turn a product name into a list of useful lowercase words."""
    t = str(text or "").lower()
    t = HINDI.sub(" ", t)
    t = PROMO.sub(" ", t)
    t = t.replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = " " + re.sub(r"\s+", " ", t).strip() + " "

    for k, v in sorted(cfg["synonyms"].items(), key=lambda kv: -len(kv[0])):
        t = t.replace(" " + k + " ", " " + v + " ")

    words = []
    for w in t.split():
        if w in cfg["stopwords"] or w.isdigit():
            continue
        # rough singular form: leaves -> leaf, tomatoes -> tomato, apples -> apple
        if w.endswith("ves") and len(w) > 4:
            w = w[:-3] + "f"
        elif w.endswith("oes") and len(w) > 4:
            w = w[:-2]
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
            w = w[:-1]
        if w not in words:
            words.append(w)
    return words


def name_score(farmer_words, product_words, soft_words):
    """0-100 score for how well a catalogue name fits a farmer name.

    Mostly checks that every important farmer word shows up (allowing typos),
    plus a smaller part that penalises extra words on the product side so
    "Spinach" prefers "Palak / Spinach" over "Malbar Spinach".
    """
    if not farmer_words or not product_words:
        return 0.0
    key_words = [w for w in farmer_words if w not in soft_words] or farmer_words
    coverage = sum(max(fuzz.ratio(w, p) for p in product_words) for w in key_words) / len(key_words)
    overall = fuzz.token_sort_ratio(" ".join(farmer_words), " ".join(product_words))
    return round(0.7 * coverage + 0.3 * overall, 1)


def pack_size(row, pc):
    """Pack size of a catalogue row in base units (grams / ml / pieces).

    Some items are sold per piece but the variant name says the weight,
    like Papaya "950 - 1050 gm", so in that case use the weight instead.
    """
    kind, factor = unit_info(row[pc["unit"]])
    child = str(row[pc["child"]] or "")

    if kind == "count":
        m = RANGE.search(child)
        if m:
            avg = (float(m.group(1)) + float(m.group(2))) / 2
            return "weight", avg * WEIGHT.get(m.group(3).lower(), 1), f"piece of about {avg:g}{m.group(3)}"
        m = SINGLE.search(child)
        if m:
            return "weight", float(m.group(1)) * WEIGHT.get(m.group(2).lower(), 1), "piece weight from variant name"

    if kind is None or not is_number(row[pc["qty"]]):
        return kind, None, "unknown"
    return kind, float(row[pc["qty"]]) * factor, "unit column"


def describe(products, i, pc, score=None):
    s = f"{products.at[i, pc['parent']]} [{str(products.at[i, pc['child']]).strip()}] (id {products.at[i, pc['id']]})"
    return s if score is None else f"{s}, score {score:g}"


def match_all(products, farmer, cfg):
    """Return one result dict per farmer row.

    status is one of: MATCHED, REVIEW, UNMATCHED, SKIPPED.
    For MATCHED rows, 'index' is the row index in the products dataframe.
    """
    pc, fc = cfg["product_columns"], cfg["farmer_columns"]
    soft = set(cfg["soft_words"])
    skip_cats = {c.lower() for c in cfg["skip_categories"]}

    pool = products
    if cfg["only_enabled"]:
        pool = pool[pool[pc["status"]].astype(str).str.strip().str.lower() == "enabled"]

    words = {i: clean_name(pool.at[i, pc["parent"]], cfg) for i in pool.index}
    packs = {i: pack_size(pool.loc[i], pc) for i in pool.index}

    results = []
    for i, f in farmer.iterrows():
        excel_row = i + 2
        name = f[fc["name"]]
        res = {"row": excel_row, "name": name, "status": None, "reason": "",
               "index": None, "score": None, "candidates": []}
        results.append(res)

        if not isinstance(name, str) or not name.strip():
            res.update(status="SKIPPED", reason="blank product name")
            continue

        fwords = clean_name(name, cfg)
        f_kind, f_factor = unit_info(f[fc["unit"]])
        f_pack = float(f[fc["pack_size"]]) if is_number(f[fc["pack_size"]]) else 1.0
        f_size = f_pack * f_factor if f_kind else None

        good, rejected = [], []
        for j in pool.index:
            s = name_score(fwords, words[j], soft)
            if s < cfg["review_threshold"] - 10:
                continue
            p_kind = packs[j][0]
            if f_kind and p_kind and f_kind != p_kind:
                rejected.append((s, j, f"unit {f[fc['unit']]} vs {pool.at[j, pc['unit']]}"))
            elif str(pool.at[j, pc["category"]]).strip().lower() in skip_cats:
                rejected.append((s, j, f"category {pool.at[j, pc['category']]}"))
            else:
                good.append((s, j))
        good.sort(key=lambda t: -t[0])
        rejected.sort(key=lambda t: -t[0])

        if not good or good[0][0] < cfg["review_threshold"]:
            reason = "nothing similar in the catalogue"
            if rejected:
                reason += "; closest but rejected: " + " | ".join(
                    f"{describe(products, j, pc, s)} ({why})" for s, j, why in rejected[:2])
            res.update(status="UNMATCHED", reason=reason)
            continue

        best_score, best_j = good[0]
        best_parent = pool.at[best_j, pc["parent"]]
        same_product = [t for t in good if pool.at[t[1], pc["parent"]] == best_parent]
        others = [t for t in good if pool.at[t[1], pc["parent"]] != best_parent]
        res["score"] = best_score
        res["candidates"] = [describe(products, j, pc, s) for s, j in good[:4]]

        # the catalogue has one row per pack size, find the one that fits
        if f_size is None:
            fits = same_product
        else:
            tol = cfg["pack_tolerance"] * f_size
            fits = [t for t in same_product
                    if packs[t[1]][1] is not None and abs(packs[t[1]][1] - f_size) <= tol]

        if best_score < cfg["match_threshold"]:
            res.update(status="REVIEW", reason=f"best score {best_score:g} is below {cfg['match_threshold']}")
        elif others and best_score - others[0][0] < cfg["tie_margin"]:
            res.update(status="REVIEW", reason="two different products score almost the same")
        elif not fits:
            sizes = ", ".join(f"{str(pool.at[j, pc['child']]).strip()} = {packs[j][1]:g}" for _, j in same_product
                              if packs[j][1] is not None)
            res.update(status="REVIEW",
                       reason=f"product found but no variant of {f_pack:g} {f[fc['unit']]} "
                              f"(catalogue has {sizes}), updating would put the price on the wrong pack")
        elif len(fits) > 1:
            res.update(status="REVIEW", reason="more than one variant with the same pack size")
        else:
            j = fits[0][1]
            res.update(status="MATCHED", index=j,
                       reason=f"score {best_score:g}, {f_pack:g} {f[fc['unit']]} pack = "
                              f"'{str(pool.at[j, pc['child']]).strip()}' ({packs[j][2]})")
    return results
