import pytest
from sqlalchemy import func, select

from app.modules.identity.models import Permission, Role
from scripts.provision_permissions import provision_all

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_unified_permission_provisioning_preserves_assignments_and_is_repeatable(m2_session):
    owner = Role(name="owner", permissions=[Permission(code="custom.preexisting")])
    worker = Role(name="worker")
    m2_session.add_all([owner, worker])
    await m2_session.commit()

    await provision_all(m2_session)
    first_count = await m2_session.scalar(select(func.count()).select_from(Permission))
    await m2_session.rollback()
    await provision_all(m2_session)
    second_count = await m2_session.scalar(select(func.count()).select_from(Permission))

    assert first_count == second_count
    await m2_session.refresh(owner, attribute_names=["permissions"])
    await m2_session.refresh(worker, attribute_names=["permissions"])
    owner_codes = {permission.code for permission in owner.permissions}
    worker_codes = {permission.code for permission in worker.permissions}
    assert "custom.preexisting" in owner_codes
    assert {"dashboard.read", "financial_reports.read", "refunds.approve"} <= owner_codes
    assert "refunds.approve" not in worker_codes
