# Settings for the catalogue updater.
# Everything that might change between deliveries lives here so the main
# code doesn't need to be touched. You can also override any key with a
# JSON file using --config.

CONFIG = {
    # column names as they appear in row 1 of each sheet
    "product_columns": {
        "id": "product_id",
        "parent": "parent_product_name",
        "child": "child_product_name",
        "price": "price",
        "mrp": "mrp_price",
        "stock": "stock",
        "qty": "quantity",
        "unit": "unit",
        "category": "Category",
        "status": "Status",
    },
    "farmer_columns": {
        "name": "Product name",
        "category": "Product Category",
        "ordered": "Ordered Quantity",
        "delivered": "Delivered Qnty",
        "unit": "Unit",
        "pack_size": "Pack Size",
        "pack_count": "Count of Pack",
        "sale_price": "Sale Price",
        "mrp": "MRP",
    },

    # words that don't help identify a product
    "stopwords": [
        "natural", "naturally", "organic", "fresh", "desi", "pc", "pcs", "piece",
        "the", "and", "of", "for", "with", "from", "grown", "ripen", "farm",
        "kg", "gm", "g", "ltr", "ml", "bundle",
    ],

    # hindi / local names -> one common word
    # (longer phrases are replaced first, so "phool gobi" beats "gobi")
    "synonyms": {
        "palak": "spinach",
        "gobi": "cauliflower",
        "phool gobi": "cauliflower",
        "pudina": "mint",
        "shimla mirch": "capsicum",
        "kela": "banana",
        "chukandar": "beetroot",
        "beet root": "beetroot",
        "beet": "beetroot",
        "salad patta": "lettuce",
        "papita": "papaya",
        "panneer": "roseapple",
        "rose apple": "roseapple",
        "dhaniya": "coriander",
        "methi": "fenugreek",
        "aloo": "potato",
        "pyaz": "onion",
        "tamatar": "tomato",
        "bhindi": "okra",
        "ladyfinger": "okra",
    },

    # variety / origin words, ok if only one side has them ("Beetroot Ooty")
    "soft_words": ["ooty", "green", "local", "hybrid", "nati", "country", "big", "small"],

    # categories that are not fresh veg/fruit, so a delivery should never land there
    # (otherwise "Beetroot" would match the beetroot kanji drink)
    "skip_categories": [
        "Ready to Eat", "Ready to Cook", "Festival Special", "Personal Care",
        "Puja (Prayer) Samagri", "Dairy Products", "A2 Milk", "Groceries", "Not Used",
    ],

    "only_enabled": True,
    "match_threshold": 85,    # score needed to update automatically
    "review_threshold": 70,   # below this the farmer item counts as unmatched
    "tie_margin": 5,          # if two different products are this close, ask a human
    "pack_tolerance": 0.10,   # pack sizes within 10% count as the same

    # what to add to stock: "delivered" = Delivered Qnty (what the task says)
    # or "packs" = Count of Pack
    "stock_source": "delivered",
}
