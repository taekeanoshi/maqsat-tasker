import hashlib, hmac, json, time
from datetime import datetime, timezone
from urllib.parse import urlencode
import pytest
from app.core.errors import ExpiredInitData, InvalidDeadline, InvalidInitData
from app.core.security import validate_init_data
from app.core.timeutils import parse_local_deadline, to_local

TOKEN = "123456:TEST_TOKEN"


def make_init(auth_date, user_id=42, token=TOKEN, tamper=False):
    data = {"auth_date": str(auth_date), "query_id": "AAA", "user": json.dumps({"id": user_id, "first_name": "T"})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    if tamper:
        data["user"] = json.dumps({"id": 999, "first_name": "Evil"})
    return urlencode(data)


def test_initdata_valid():
    assert validate_init_data(make_init(int(time.time())), TOKEN)["id"] == 42


def test_initdata_tampered_user_rejected():
    with pytest.raises(InvalidInitData):
        validate_init_data(make_init(int(time.time()), tamper=True), TOKEN)


def test_initdata_wrong_token_rejected():
    with pytest.raises(InvalidInitData):
        validate_init_data(make_init(int(time.time()), token="999:OTHER"), TOKEN)


def test_initdata_missing_hash_rejected():
    with pytest.raises(InvalidInitData):
        validate_init_data("auth_date=1&user=%7B%22id%22%3A1%7D", TOKEN)


def test_initdata_expired():
    with pytest.raises(ExpiredInitData):
        validate_init_data(make_init(int(time.time()) - 7200), TOKEN, max_age_seconds=3600)


def test_deadline_conversion_almaty_to_utc():
    dt = parse_local_deadline("05.10.2026 18:00", "Asia/Almaty")  # UTC+5
    assert dt == datetime(2026, 10, 5, 13, 0, tzinfo=timezone.utc)
    assert to_local(dt, "Asia/Almaty").strftime("%d.%m.%Y %H:%M") == "05.10.2026 18:00"


def test_deadline_invalid_format():
    with pytest.raises(InvalidDeadline):
        parse_local_deadline("tomorrow 6pm", "Asia/Almaty")
