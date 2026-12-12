import pytest
from starlette.exceptions import HTTPException

from app.core.exceptions import ConflictError

pytestmark = pytest.mark.asyncio


async def test_inherited_conflict_and_framework_errors(client, test_app):
    class ChildConflict(ConflictError):
        pass

    async def inherited():
        raise ChildConflict()

    async def limited():
        raise HTTPException(429, headers={"Retry-After": "3"})

    test_app.add_api_route("/test/inherited", inherited)
    test_app.add_api_route("/test/limited", limited)
    assert (await client.get("/test/inherited")).status_code == 409
    missing = await client.get("/missing")
    assert missing.status_code == 404
    assert missing.json()["error"]["request_id"] == missing.headers["x-request-id"]
    assert (
        await client.get("/health/live", headers={"X-Request-ID": "client"})
    ).status_code == 200
    limited_response = await client.get("/test/limited")
    assert limited_response.headers["retry-after"] == "3"


async def test_request_ids_validation_and_error_logs(client, caplog):
    first = await client.get("/health/live", headers={"X-Request-ID": "untrusted"})
    second = await client.get("/health/live", headers={"X-Request-ID": "untrusted"})
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    assert first.headers["x-request-id"] != "untrusted"
    invalid = await client.post(
        "/test/validation", json={"value": "sensitive-password"}
    )
    assert "sensitive-password" not in invalid.text
    response = await client.get("/test/unexpected")
    assert any(
        record.request_id == response.headers["x-request-id"]
        and record.status_code == 500
        and record.duration_ms >= 0
        for record in caplog.records
        if record.message == "request completed"
    )


async def test_readiness_timeout(client, test_app):
    import asyncio

    class SlowEngine:
        async def dispose(self):
            pass

        def connect(self):
            class Connection:
                async def __aenter__(self):
                    await asyncio.sleep(3)

                async def __aexit__(self, *args):
                    pass

            return Connection()

    test_app.state.db_engine = SlowEngine()
    assert (await client.get("/health/ready")).status_code == 503


async def test_errors_include_request_id_and_standard_shape(client):
    for path, status, code in (
        ("/test/not-found", 404, "RESOURCE_NOT_FOUND"),
        ("/test/conflict", 409, "CONFLICT"),
        ("/test/denied", 403, "PERMISSION_DENIED"),
    ):
        response = await client.get(path)
        assert response.status_code == status
        assert response.headers["x-request-id"]
        assert response.json()["error"]["code"] == code
        assert (
            response.json()["error"]["request_id"] == response.headers["x-request-id"]
        )


async def test_validation_errors_are_safe(client):
    response = await client.post("/test/validation", json={})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


async def test_unexpected_errors_are_safe(client):
    response = await client.get("/test/unexpected")

    assert response.status_code == 500
    assert "secret internal detail" not in response.text
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


async def test_liveness_does_not_require_database(client):
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_uses_controlled_engine(client, test_app):
    class ReadyConnection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def execute(self, statement):
            return None

    class ReadyEngine:
        def connect(self):
            return ReadyConnection()

        async def dispose(self):
            return None

    test_app.state.db_engine = ReadyEngine()
    response = await client.get("/health/ready")

    assert response.status_code == 200


async def test_readiness_returns_503_when_database_fails(client, test_app):
    class FailedEngine:
        def connect(self):
            raise OSError("secret database detail")

        async def dispose(self):
            return None

    test_app.state.db_engine = FailedEngine()
    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert "secret database detail" not in response.text
