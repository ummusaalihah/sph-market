import pytest

from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.modules.orders.store_config import accepted, documents


def test_production_serves_the_approved_policies(monkeypatch):
    monkeypatch.delenv("POLICY_EFFECTIVE_DATE", raising=False)
    config = Settings(_env_file=None, app_env="production")
    policies = documents(config)
    assert set(policies) == {"terms", "refunds", "privacy"}
    for doc in policies.values():
        assert doc["effective"] == "2026-12-21"
        assert doc["published"] and doc["sections"]
        assert "owner review" not in str(doc["sections"])
    with pytest.raises(ConflictError, match="Review the current terms"):
        accepted(config, None)


def test_future_publication_blocks_production_orders():
    config = Settings(
        _env_file=None, app_env="production", policy_effective_date="2099-01-01"
    )
    assert not documents(config)["terms"]["published"]
    with pytest.raises(ConflictError, match="awaiting publication"):
        accepted(config, None)
