"""GST state code lookup and GSTIN prefix consistency checks.

Keep this mapping isolated so official code-list updates do not require changes
to invoice calculation logic. Legacy codes are retained for historic records.
"""

import re

GST_STATE_NAMES: dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman and Diu (legacy code)",
    "26": "Dadra and Nagar Haveli (legacy code)",
    "27": "Maharashtra",
    "28": "Andhra Pradesh (legacy code)",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def state_name_for_code(code: str | None) -> str | None:
    """Return the GST state label for a stored code, or None if not recognized."""
    return GST_STATE_NAMES.get(code or "")


def normalize_and_validate_state(
    gstin: str | None,
    state_code: str | None,
) -> tuple[str | None, str | None]:
    """Normalize GSTIN/state fields and validate structure and prefix agreement."""
    gst = (gstin or "").strip().upper() or None
    state = (state_code or "").strip() or None
    if gst is not None:
        if not GSTIN_PATTERN.fullmatch(gst):
            raise ValueError("GSTIN must have the standard 15-character GST structure.")
        prefix = gst[:2]
        if prefix not in GST_STATE_NAMES:
            raise ValueError("GSTIN begins with an unrecognized GST state/territory code.")
        if state is None:
            state = prefix
    if state is not None:
        if not re.fullmatch(r"[0-9]{2}", state):
            raise ValueError("State code must be a 2-digit GST numeric code.")
        if state not in GST_STATE_NAMES:
            raise ValueError("State code is not in the supported GST state/territory code list.")
    if gst is not None and state is not None and gst[:2] != state:
        raise ValueError("State code must match the first two digits of GSTIN.")
    return gst, state
