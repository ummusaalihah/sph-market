import hashlib
import hmac

from app.modules.notifications.webhooks import verify_meta_signature


def test_meta_signature_uses_original_body_and_app_secret():
    body = b'{"object":"whatsapp_business_account","entry":[]}'
    secret = "test-app-secret"
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_meta_signature(body, signature, secret)
    assert not verify_meta_signature(body + b" ", signature, secret)
    assert not verify_meta_signature(body, "sha256=" + "0" * 64, secret)
    assert not verify_meta_signature(body, "bad", secret)
