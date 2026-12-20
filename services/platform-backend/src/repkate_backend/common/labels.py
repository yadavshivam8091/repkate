"""Turning a field name into something a person reads.

One implementation, because there were two: `workflow_service`'s knew that
`gstin` is an acronym and `workflow_app_service`'s did not, so the SAME field
arrived as "GSTIN" on the setup form and "Gstin" as a column header on the
screen that form filled in. A person seeing both cannot tell which one is the
typo.
"""

from __future__ import annotations

#: Acronyms an Indian SMB reads every day. Lower-cased keys; the value is what
#: gets shown. Anything absent is title-cased normally, so this list being
#: incomplete costs a capital letter rather than correctness.
ACRONYMS = {
    "gstin": "GSTIN",
    "gst": "GST",
    "gstn": "GSTN",
    "pan": "PAN",
    "tan": "TAN",
    "hsn": "HSN",
    "sac": "SAC",
    "irn": "IRN",
    "awb": "AWB",
    "upi": "UPI",
    "ifsc": "IFSC",
    "msme": "MSME",
    "tds": "TDS",
    "pf": "PF",
    "esi": "ESI",
    "esic": "ESIC",
    "sku": "SKU",
    "id": "ID",
    "otp": "OTP",
    "hs": "HS",
    "cin": "CIN",
    "ecr": "ECR",
    "boq": "BOQ",
    "amc": "AMC",
    "ndr": "NDR",
    "cod": "COD",
}


def humanise(raw: str) -> str:
    """`gstin` → "GSTIN" · `bill_number` → "Bill number" · `party_pan` → "Party PAN".

    Sentence case, not title case: "Bill number" is how a person writes it, and
    "Bill Number" is how software does. An acronym is never lower-cased back
    down, including when it lands first.
    """
    words = [word for word in str(raw).replace("-", " ").replace("_", " ").split() if word]
    if not words:
        return ""
    out = [ACRONYMS.get(word.lower(), word.lower()) for word in words]
    first = out[0]
    out[0] = first if first.isupper() else first[:1].upper() + first[1:]
    return " ".join(out)
