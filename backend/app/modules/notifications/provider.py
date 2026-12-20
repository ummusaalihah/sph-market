from dataclasses import dataclass
from typing import Protocol

import httpx


@dataclass(frozen=True)
class SendResult:
    message_id: str


class TransientNotificationError(Exception):
    def __init__(self, code: str, retry_after: int | None = None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


class PermanentNotificationError(Exception):
    pass


class UncertainNotificationError(Exception):
    pass


class NotificationProvider(Protocol):
    name: str

    async def send(
        self,
        recipient: str,
        template: str,
        language: str,
        parameters: list[str],
        *,
        document: bytes | None = None,
    ) -> SendResult: ...


class MockNotificationProvider:
    name = "mock"

    def __init__(self) -> None:
        self.documents: list[bytes] = []
        self.sent: list[tuple[str, str, str, list[str]]] = []

    async def send(
        self,
        recipient: str,
        template: str,
        language: str,
        parameters: list[str],
        *,
        document: bytes | None = None,
    ) -> SendResult:
        if document:
            self.documents.append(document)
        self.sent.append((recipient, template, language, parameters))
        return SendResult(f"mock-{len(self.sent)}")


class DisabledNotificationProvider:
    name = "disabled"

    async def send(
        self,
        recipient: str,
        template: str,
        language: str,
        parameters: list[str],
        *,
        document: bytes | None = None,
    ) -> SendResult:
        raise PermanentNotificationError("provider_not_configured")


class MetaNotificationProvider:
    name = "meta"

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        api_version: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if (
            not access_token
            or not phone_number_id.isdigit()
            or not api_version.startswith("v")
        ):
            raise ValueError("Valid Meta WhatsApp configuration is required")
        self._token = access_token
        self._phone_id = phone_number_id
        self._version = api_version
        self._client = client

    async def send(
        self,
        recipient: str,
        template: str,
        language: str,
        parameters: list[str],
        *,
        document: bytes | None = None,
    ) -> SendResult:
        payload = {
            "messaging_product": "whatsapp",
            "to": recipient.removeprefix("+"),
            "type": "template",
            "template": {"name": template, "language": {"code": language}},
        }
        if parameters:
            payload["template"]["components"] = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": value} for value in parameters
                    ],
                }
            ]

        async def request(client: httpx.AsyncClient):
            if document:
                try:
                    upload = await client.post(
                        f"/{self._version}/{self._phone_id}/media",
                        headers={"Authorization": f"Bearer {self._token}"},
                        data={
                            "messaging_product": "whatsapp",
                            "type": "application/pdf",
                        },
                        files={
                            "file": ("SPH-receipt.pdf", document, "application/pdf")
                        },
                        follow_redirects=False,
                    )
                    if upload.status_code == 429 or upload.status_code >= 500:
                        raise TransientNotificationError("media_upload_unavailable")
                    if not upload.is_success:
                        raise PermanentNotificationError("media_upload_rejected")
                    media = upload.json()["id"]
                    if not isinstance(media, str) or not media.isdigit():
                        raise ValueError
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    raise TransientNotificationError("media_upload_failed") from exc
                payload["template"].setdefault("components", []).insert(
                    0,
                    {
                        "type": "header",
                        "parameters": [
                            {
                                "type": "document",
                                "document": {
                                    "id": media,
                                    "filename": "SPH-receipt.pdf",
                                },
                            }
                        ],
                    },
                )
            return await client.post(
                f"/{self._version}/{self._phone_id}/messages",
                headers={"Authorization": f"Bearer {self._token}"},
                json=payload,
                follow_redirects=False,
            )

        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    base_url="https://graph.facebook.com", timeout=10.0
                ) as client:
                    response = await request(client)
            else:
                response = await request(self._client)
        except httpx.HTTPError as exc:
            raise UncertainNotificationError("provider_outcome_unknown") from exc
        if response.status_code == 429:
            value = response.headers.get("Retry-After", "")
            retry_after = int(value) if value.isdigit() else None
            raise TransientNotificationError("provider_rate_limited", retry_after)
        if response.status_code >= 500:
            raise UncertainNotificationError("provider_outcome_unknown")
        if response.status_code >= 400:
            raise PermanentNotificationError("provider_rejected_message")
        try:
            body = response.json()
            message_id = body["messages"][0]["id"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise UncertainNotificationError("provider_response_invalid") from exc
        if not isinstance(message_id, str) or not message_id.startswith("wamid."):
            raise UncertainNotificationError("provider_response_invalid")
        return SendResult(message_id)


def select_notification_provider(config) -> NotificationProvider:
    if config.app_env == "production" and config.notification_provider == "mock":
        raise RuntimeError("Mock WhatsApp provider is not allowed in production")
    if config.notification_provider == "disabled":
        return DisabledNotificationProvider()
    if config.notification_provider == "mock":
        return MockNotificationProvider()
    if (
        not config.whatsapp_access_token
        or not config.whatsapp_phone_number_id
        or not config.whatsapp_app_secret
        or not config.whatsapp_verify_token
    ):
        raise RuntimeError("Meta WhatsApp credentials and webhook secrets are required")
    return MetaNotificationProvider(
        config.whatsapp_access_token,
        config.whatsapp_phone_number_id,
        config.whatsapp_api_version,
    )
