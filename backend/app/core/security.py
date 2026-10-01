import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl
from app.core.errors import ExpiredInitData, InvalidInitData


def validate_init_data(init_data: str, bot_token: str, max_age_seconds: int = 3600, now: float | None = None) -> dict:
    """Validate Telegram Mini App initData per the official algorithm.
    Returns the parsed Telegram user dict (contains the verified telegram id)."""
    if not init_data or not bot_token:
        raise InvalidInitData()
    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise InvalidInitData()
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise InvalidInitData()
    try:
        auth_date = int(pairs["auth_date"])
        user = json.loads(pairs["user"])
        int(user["id"])
    except (KeyError, ValueError, TypeError):
        raise InvalidInitData()
    current = now if now is not None else time.time()
    if current - auth_date > max_age_seconds or auth_date - current > 60:
        raise ExpiredInitData()
    return user
