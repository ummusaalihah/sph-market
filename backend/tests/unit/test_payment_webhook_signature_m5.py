import hashlib
import hmac
from datetime import UTC, datetime

from app.modules.payments.webhooks import verify_paystack_signature


def test_modern_signature_uses_raw_body_timestamp_and_any_rotation_secret():
    raw = b'{"event":"charge.success", "data":{"reference":"PAY-M5-A"}}'
    now = int(datetime.now(UTC).timestamp())
    digest = hmac.new(b"whsec_new", f"{now}.".encode() + raw, hashlib.sha512).hexdigest()
    header = f"t={now},v1=whk_old:{'0' * 128},v1=whk_new:{digest}"
    assert verify_paystack_signature(raw, header, None, ["whsec_old", "whsec_new"], None, False, now=now)
    assert not verify_paystack_signature(raw.replace(b" ", b""), header, None, ["whsec_new"], None, False, now=now)
    assert not verify_paystack_signature(raw, header, None, ["whsec_new"], None, False, now=now + 301)


def test_bad_modern_header_never_falls_back_to_legacy():
    raw = b'{"event":"charge.success"}'
    legacy = hmac.new(b"sk_test_key", raw, hashlib.sha512).hexdigest()
    assert not verify_paystack_signature(raw, "t=bad,v1=whk_bad:bad", legacy, ["whsec_new"], "sk_test_key", True)
    assert verify_paystack_signature(raw, None, legacy, ["whsec_new"], "sk_test_key", True)
    assert not verify_paystack_signature(raw, None, legacy, ["whsec_new"], "sk_test_key", False)
