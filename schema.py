"""
schema.py — how each Ginesys export maps to the app"s canonical columns.

Matched against the REAL Kasam Selections exports (Sep 2026):
  * header_row  : 1-based row where the header sits (SMR/DCO have 2 title rows)
  * aliases     : canonical name -> accepted real header spellings
                  (case/space-insensitive; typos like DEPARTEMENT included)
  * required    : must be present, else the upload is rejected
  * mode        : "append_by_date" -> new rows REPLACE only the same dates, all
                  other history is untouched (add, never wipe).
                  "snapshot"       -> the report is a point-in-time stock
                  position; latest snapshot becomes current (old one is backed up).
If Ginesys renames a header, add the new spelling to that field"s aliases.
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
            "PARTY/SUPPLIER NAME": ["VENDOR", "PARTY/SUPPLIER NAME", "SUB CATEGORY"],
            "STYLE CODE": ["STYLE CODE"],
            "BRAND": ["BRAND"],
        },
        "required": ["SITENAME", "BILLDATE", "DIVISION", "SECTION", "DEPARTMENT",
                     "BARCODE", "RSP", "COST PRICE", "NETQTY", "NETAMT",
                     "PARTY/SUPPLIER NAME", "BILLNO"],
        "key_cols": ["SITENAME", "BILLDATE", "BARCODE", "BILLNO"],
        "text_cols": ["BARCODE", "BILLNO", "STYLE CODE", "BRAND"],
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
            # In the GRC (purchase) export the party name sits in the SUB CATEGORY column.
            "PARTY/SUPPLIER NAME": ["SUB CATEGORY", "SUPPLIER_NAME", "PARTY/SUPPLIER NAME"],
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
        "required": ["OWNER SITE NAME", "GOOD INWARD DATE", "PARTY/SUPPLIER NAME",
                     "DIVISION", "SECTION", "DEPARTMENT", "BARCODE", "RATE", "RSP",
                     "MRP", "QTY", "RECEIVE_NO"],
        "key_cols": ["OWNER SITE NAME", "GOOD INWARD DATE", "BARCODE", "RECEIVE_NO"],
        "text_cols": ["BARCODE", "RECEIVE_NO", "STYLE CODE", "BRAND"],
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
            "DOC NO": ["DOC NO"],
            "DCO STATUS": ["DCO STATUS"],
            "REMARKS": ["REMARKS"],          # holds the real destination store, e.g. "MSM-BELAGAVI"
        },
        "required": ["STOCK DISPATCH FROM", "STORE NAME", "DCO Date", "Barcode",
                     "DIVISION", "DEPARTMENT", "SECTION", "Rate", "MRP", "RSP",
                     "QTY", "DOC NO"],
        "key_cols": ["STORE NAME", "DCO Date", "Barcode", "DOC NO"],
        "text_cols": ["Barcode", "DOC NO", "STYLE CODE", "BRAND", "REMARKS"],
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
        },
        "required": ["SITE NAME", "BARCODE", "DIVISION", "SECTION", "DEPARTMENT",
                     "MRP", "COST PRICE", "CLOSING"],
        "key_cols": ["SITE NAME", "BARCODE"],
        "text_cols": ["BARCODE", "STYLE CODE", "BRAND"],
        "numeric_cols": ["MRP", "RSP", "COST PRICE", "CLOSING"],
    },
}
