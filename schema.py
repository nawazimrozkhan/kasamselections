"""
schema.py - how each Ginesys export maps to the app's canonical columns.

  * header_row  : 1-based row where the header sits (SMR/DCO have 2 title rows)
  * aliases     : canonical name -> accepted real header spellings
                  (case/space-insensitive; typos like DEPARTEMENT included)
  * required    : must be present, else the upload is rejected
  * mode        : "append_by_date" -> new rows REPLACE only the same dates, all
                  other history is untouched (add, never wipe).
                  "snapshot"       -> point-in-time stock position; latest
                  snapshot becomes current (old one is backed up).
PARTY is the vendor/party of the item and always comes from the SUB CATEGORY column
(the DSR "VENDOR" column is the group's internal entity, not the party).
If Ginesys renames a header, add the new spelling to that field's aliases.
"""

REPORTS = {
    "DSR": {
        "header_row": 1,
        "mode": "append_by_date",
        "date_col": "BILLDATE",
        "aliases": {
            "SITENAME": ["SITENAME"],
            "BILLDATE": ["BILLDATE"],
            "BILLNO": ["BILLNO"],
            "DIVISION": ["DIVISION"],
            "SECTION": ["SECTION"],
            "DEPARTMENT": ["DEPARTMENT", "DEPARTEMENT"],
            "BARCODE": ["BARCODE"],
            "RSP": ["RSP"],
            "COST PRICE": ["COST", "COST PRICE"],
            "NETQTY": ["BILL QUANTITY", "NETQTY"],
            "NETAMT": ["NET AMOUNT", "NETAMT"],
            "PARTY": ["SUB CATEGORY", "SUBCATEGORY"],
            "STYLE CODE": ["STYLE CODE"],
            "BRAND": ["BRAND"],
        },
        "required": ["SITENAME", "BILLDATE", "DIVISION", "SECTION", "DEPARTMENT",
                     "BARCODE", "RSP", "COST PRICE", "NETQTY", "NETAMT", "PARTY", "BILLNO"],
        "key_cols": ["SITENAME", "BILLDATE", "BARCODE", "BILLNO"],
        "text_cols": ["BARCODE", "BILLNO", "STYLE CODE", "BRAND", "PARTY"],
        "numeric_cols": ["RSP", "COST PRICE", "NETQTY", "NETAMT"],
    },
    "GRC": {
        "header_row": 1,
        "mode": "append_by_date",
        "date_col": "GOOD INWARD DATE",
        "aliases": {
            "OWNER SITE NAME": ["OWNER SITE NAME"],
            "GOOD INWARD DATE": ["GOOD INWARD DATE"],
            "RECEIVE_NO": ["RECEIVE_NO"],
            "PARTY": ["SUB CATEGORY", "SUBCATEGORY", "SUPPLIER_NAME"],
            "DIVISION": ["DIVISION"],
            "SECTION": ["SECTION"],
            "DEPARTMENT": ["DEPARTEMENT", "DEPARTMENT"],
            "BARCODE": ["BARCODE"],
            "RATE": ["RATE"],
            "RSP": ["RSP"],
            "MRP": ["MRP"],
            "QTY": ["RECEIVED_QUANTITY", "QTY"],
            "STYLE CODE": ["STYLE CODE"],
            "BRAND": ["BRAND"],
        },
        "required": ["OWNER SITE NAME", "GOOD INWARD DATE", "PARTY",
                     "DIVISION", "SECTION", "DEPARTMENT", "BARCODE", "RATE", "RSP",
                     "MRP", "QTY", "RECEIVE_NO"],
        "key_cols": ["OWNER SITE NAME", "GOOD INWARD DATE", "BARCODE", "RECEIVE_NO"],
        "text_cols": ["BARCODE", "RECEIVE_NO", "STYLE CODE", "BRAND", "PARTY"],
        "numeric_cols": ["RATE", "RSP", "MRP", "QTY"],
    },
    "DCO": {
        "header_row": 3,
        "mode": "append_by_date",
        "date_col": "DCO Date",
        "aliases": {
            "STOCK DISPATCH FROM": ["FROM", "STOCK DISPATCH FROM"],
            "STORE NAME": ["SITE NAME", "STORE NAME"],
            "DCO Date": ["DCO DATE"],
            "Barcode": ["BARCODE"],
            "DIVISION": ["DIVISION"],
            "DEPARTMENT": ["DEPARTMENT", "DEPARTEMENT"],
            "SECTION": ["SECTION"],
            "Rate": ["RATE"],
            "MRP": ["MRP"],
            "RSP": ["RSP"],
            "QTY": ["QTY", "RECEIVED_QUANTITY"],
            "STYLE CODE": ["STYLE CODE"],
            "BRAND": ["BRAND"],
            "PARTY": ["SUB CATEGORY", "SUBCATEGORY"],
            "DOC NO": ["DOC NO"],
            "DCO STATUS": ["DCO STATUS"],
            "REMARKS": ["REMARKS"],          # holds the real destination store, e.g. "MSM-BELAGAVI"
        },
        "required": ["STOCK DISPATCH FROM", "STORE NAME", "DCO Date", "Barcode",
                     "DIVISION", "DEPARTMENT", "SECTION", "Rate", "MRP", "RSP",
                     "QTY", "DOC NO", "PARTY"],
        "key_cols": ["STORE NAME", "DCO Date", "Barcode", "DOC NO"],
        "text_cols": ["Barcode", "DOC NO", "STYLE CODE", "BRAND", "REMARKS", "PARTY"],
        "numeric_cols": ["Rate", "MRP", "RSP", "QTY"],
    },
    "SMR": {
        "header_row": 3,
        "mode": "snapshot",
        "date_col": None,
        "aliases": {
            "SITE NAME": ["SITE NAME"],
            "BARCODE": ["BARCODE"],
            "DIVISION": ["DIVISION"],
            "SECTION": ["SECTION"],
            "DEPARTMENT": ["DEPARTMENT", "DEPARTEMENT"],
            "MRP": ["MRP"],
            "RSP": ["RSP"],
            "COST PRICE": ["COST", "COST PRICE"],
            "CLOSING": ["EFFECTIVE STOCK", "CLOSINGSTOCKQTY", "CLOSING"],
            "INWARD DATE": ["LAST INWARD DATE"],
            "STYLE CODE": ["STYLE", "STYLE CODE"],
            "BRAND": ["BRAND"],
            "PARTY": ["SUBCATEGORY", "SUB CATEGORY"],
            "SIZE": ["SIZE"],
        },
        "required": ["SITE NAME", "BARCODE", "DIVISION", "SECTION", "DEPARTMENT",
                     "MRP", "COST PRICE", "CLOSING", "PARTY"],
        "key_cols": ["SITE NAME", "BARCODE"],
        "text_cols": ["BARCODE", "STYLE CODE", "BRAND", "PARTY", "SIZE"],
        "numeric_cols": ["MRP", "RSP", "COST PRICE", "CLOSING"],
    },
}