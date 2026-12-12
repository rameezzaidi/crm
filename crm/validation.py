import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from core.errors import ApiError

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^[0-9+()\-\s.]{5,30}$")
_URL = re.compile(r"^https?://[^\s]+$", re.I)
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def clean_value(f, raw):
    """Validate/normalise one value for field definition `f`. Returns None for empty. Raises ValueError(message)."""
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None
    t = f.type
    if t in ("text", "longtext", "email", "phone", "url"):
        if not isinstance(raw, str):
            raise ValueError("Must be text.")
        v = raw.strip()
        limit = f.max_length or (5000 if t == "longtext" else 255)
        if len(v) > limit:
            raise ValueError(f"At most {limit} characters.")
        if t == "email" and not _EMAIL.match(v):
            raise ValueError("Enter a valid email address.")
        if t == "phone" and not _PHONE.match(v):
            raise ValueError("Enter a valid phone number.")
        if t == "url" and not _URL.match(v):
            raise ValueError("Enter a valid web address starting with http:// or https://.")
        return v
    if t in ("number", "currency", "percent"):
        if isinstance(raw, bool):
            raise ValueError("Must be a number.")
        try:
            d = Decimal(str(raw))
        except InvalidOperation:
            raise ValueError("Must be a number.")
        if not d.is_finite() or abs(d) > Decimal("1e15"):
            raise ValueError("Number is out of range.")
        return float(d) if d != d.to_integral() else int(d)
    if t == "checkbox":
        if isinstance(raw, bool):
            return raw
        if str(raw).lower() in ("true", "1", "yes"):
            return True
        if str(raw).lower() in ("false", "0", "no"):
            return False
        raise ValueError("Must be true or false.")
    if t == "date":
        try:
            return date.fromisoformat(str(raw)[:10]).isoformat()
        except ValueError:
            raise ValueError("Use the format YYYY-MM-DD.")
    if t == "datetime":
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).isoformat()
        except ValueError:
            raise ValueError("Use a valid date and time.")
    if t == "picklist":
        if str(raw) not in (f.picklist_values or []):
            raise ValueError("Choose one of the listed values.")
        return str(raw)
    if t == "lookup":
        if not _UUID.match(str(raw)):
            raise ValueError("Invalid reference.")
        return str(raw).lower()
    raise ValueError("Unsupported field type.")


def clean_record(fields, incoming: dict, *, partial: bool, editable: set[str]) -> dict:
    """Validate `incoming` against field defs. Unknown or read-only fields are rejected. Raises ApiError(422)."""
    by_name = {f.api_name: f for f in fields}
    errors, out = {}, {}
    for k in incoming:
        if k not in by_name:
            errors[k] = "Unknown field."
        elif k not in editable:
            errors[k] = "You cannot edit this field."
    for f in fields:
        if f.api_name not in editable:
            continue
        if f.api_name not in incoming:
            if not partial and f.required:
                errors[f.api_name] = "This field is required."
            continue
        try:
            v = clean_value(f, incoming[f.api_name])
        except ValueError as e:
            errors[f.api_name] = str(e)
            continue
        if v is None and f.required:
            errors[f.api_name] = "This field is required."
            continue
        out[f.api_name] = v
    if errors:
        raise ApiError(422, "validation", "Please check the highlighted fields.", fields=errors)
    return out
