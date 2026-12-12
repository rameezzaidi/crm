import base64
import io

import pyotp
import qrcode
import qrcode.image.svg


def new_secret() -> str:
    return pyotp.random_base32()


def qr_data_url(issuer: str, label: str, secret: str) -> tuple[str, str]:
    uri = pyotp.TOTP(secret).provisioning_uri(name=label, issuer_name=issuer)
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=1)
    buf = io.BytesIO()
    img.save(buf)
    return uri, "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


def verify_totp(secret: str, token: str) -> bool:
    """Accepts the current 30 s code and one step either side (clock drift)."""
    if not (token.isdigit() and len(token) == 6):
        return False
    try:
        return pyotp.TOTP(secret).verify(token, valid_window=1)
    except Exception:
        return False
