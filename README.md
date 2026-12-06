# Sudh Desi catalogue updater

Assignment for the Sudh Desi AI internship (Internshala).

The task: we get a farmer delivery sheet with new prices and delivered quantities, and the product catalogue has to be updated from it. The product names in the two sheets don't match exactly, so the script has to work out which catalogue product each farmer item is.

What gets updated for a matched product:

- `price` ← Sale Price (overwrite)
- `mrp_price` ← MRP (overwrite)
- `stock` ← old stock + Delivered Qnty

Nothing else in the catalogue is touched.

## Running it

```bash
pip install -r requirements.txt

python update_catalogue.py \
    --products "data/Product Details XL.xls" \
    --farmer "data/Farmer Extract XL.xls" \
    --out-dir output
```

This creates two files in `output/`:

- `Product Details XL - Updated.xlsx`: the catalogue with the changes applied
- `Match Report.xlsx`: what was updated (old and new values) and why, what needs a manual check, which farmer items weren't found, and any data problems

Tests: `python -m pytest -q`

The input sheets aren't in the repo since they're Sudh Desi's data. Put them in `data/`.

## How the matching works

**1. Clean the names.** Lowercase, remove the Hindi text and stuff like "(25 rs refund on glass jar return)", and drop filler words like natural/fresh/desi/pc. Hindi names get mapped to English through a small synonym list (palak → spinach, gobi → cauliflower, pudina → mint ...), and plurals become singular.

**2. Score every catalogue product** with rapidfuzz. Most of the score checks that each important word of the farmer name is in the product name. It's fuzzy, so typos still match. The rest is a word-order-independent comparison that penalises extra words, so "Palak" ends up at *Palak / Spinach* and not at *Malbar Spinach*. Words like "Ooty" or "Green" are allowed to be missing.

**3. Throw out wrong kinds of products.** If the units can't be the same thing (kg vs ml), or the product is in a category like Ready to Eat / Groceries / Not Used, it's skipped. This stops "Beetroot Ooty" from matching the beetroot kanji drink.

**4. Pick the right pack.** The catalogue has one row per pack size (250 g, 500 g, 1 kg ...). The farmer Pack Size is converted to grams and compared with each variant, with 10% tolerance. Some things are sold per piece but the variant name has the weight (Papaya "950 - 1050 gm"), so that weight is used.

**5. Decide.**

- **Updated:** score ≥ 85, no other product close behind, and exactly one variant with the right pack size
- **Needs review:** score between 70 and 85, two products almost tied, or no variant with that pack size. These are *not* applied.
- **Unmatched:** nothing above 70. These are the extra products the catalogue doesn't have.

I preferred leaving something for a person to check over writing a price onto the wrong product.

**Missing / bad data:**

- An empty or non-numeric price or MRP keeps the old value.
- Sale Price higher than MRP, Delivered more than Ordered, and Count of Pack not matching Delivered / Pack Size all get flagged.
- Blank existing stock is treated as 0 and flagged.

All of this goes into the Data Issues sheet.

## Result on the given files

| Farmer item | Result |
|---|---|
| Palak | updated → Palak / Spinach - Natural |
| Yellow Capsicum | updated → Yellow Capsicum, 250 g pack (farmer pack size is 0.25 kg) |
| Raw Banana | updated → Raw Banana (For Curry) |
| Papaya | updated → Papaya, ~1 kg piece |
| Rose Apple | needs review: farmer pack is 250 g but the catalogue only has 500 g and 1 kg |
| Cauliflower, Lettuce Green, Mint Leaves | not in the catalogue |
| Beetroot Ooty | not in the catalogue (only the beetroot kanji drink, which is a different product) |

Only 7 cells change in the catalogue. I diffed the original and updated files to check that.

## Things to note

- The task says to add Delivered Qnty to stock, so that's the default. But stock is counted in packs, and for small packs this undercounts: Yellow Capsicum comes as 2 kg, which is 8 packs of 250 g. `--stock-source packs` adds Count of Pack instead.
- Column names, thresholds, synonyms and skipped categories are all in `config.py`. They can also be overridden with `--config my_settings.json`, so a new delivery file is just one command. If the review sheet shows a name that should have matched (say "salad patta"), add it to the synonyms.
- The `.xls` files are actually xlsx inside, so they're read from bytes and openpyxl detects the format.

Built with Python, pandas, openpyxl and rapidfuzz.
