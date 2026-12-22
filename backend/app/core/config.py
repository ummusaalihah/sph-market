import re
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SPH Market"
    app_version: str = "0.1.0"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = False
    run_embedded_worker: bool = False
    worker_idle_interval_seconds: int = Field(default=10, ge=1, le=3600)
    worker_active_interval_seconds: int = Field(default=1, ge=1, le=3600)
    worker_error_interval_seconds: int = Field(default=10, ge=1, le=3600)
    worker_shutdown_timeout_seconds: int = Field(default=15, ge=1, le=300)
    api_v1_prefix: str = "/api/v1"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str = ""
    test_database_url: str = ""
    jwt_secret: str = ""
    jwt_issuer: str = "sph-market"
    jwt_audience: str = "sph-market-admin"
    access_token_lifetime_seconds: int = 900
    refresh_session_lifetime_seconds: int = 604800
    trusted_origins: list[str] = []
    refresh_cookie_name: str = "sph_refresh_token"
    refresh_cookie_secure: bool | None = None
    quote_rate_limit_per_minute: int = Field(default=30, gt=0)
    tracking_rate_limit_per_15_minutes: int = Field(default=10, gt=0)
    fx_provider: Literal["exchangerate_api", "disabled"] = "exchangerate_api"
    payment_provider: Literal["mock", "paystack"] = "mock"
    paystack_secret_key: str = ""
    paystack_callback_url: str = "http://127.0.0.1:3000/payment/return"
    paystack_webhook_secrets: list[str] = []
    paystack_allow_legacy_signature: bool = False
    r2_account_id: str = ""
    r2_bucket_name: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_public_base_url: str = ""
    payment_initialize_rate_limit_per_15_minutes: int = Field(default=10, gt=0)
    payment_verify_rate_limit_per_15_minutes: int = Field(default=10, gt=0)
    notification_provider: Literal["mock", "meta", "disabled"] = "mock"
    whatsapp_retention_enabled: bool = False
    whatsapp_simulator_enabled: bool = False
    whatsapp_bot_enabled: bool = False
    whatsapp_business_account_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_api_version: str = "v27.0"
    storefront_palette: Literal["market", "indigo"] = "market"
    storefront_origin: str = ""
    policy_effective_date: str = Field(
        default_factory=lambda data: (
            "2026-12-21" if data.get("app_env") == "production" else ""
        )
    )
    review_checkout_terms: bool = False
    whatsapp_document_templates: list[
        Literal["payment_confirmed", "balance_payment_confirmed"]
    ] = []
    whatsapp_amount_templates: list[
        Literal["payment_confirmed", "balance_payment_confirmed"]
    ] = []
    whatsapp_templates: dict[str, str] = {}

    @model_validator(mode="after")
    def validate_messaging(self):
        if self.whatsapp_bot_enabled and (
            self.whatsapp_simulator_enabled
            or self.notification_provider != "meta"
            or not all(
                (
                    self.whatsapp_app_secret,
                    self.whatsapp_verify_token,
                    self.whatsapp_access_token,
                )
            )
            or not self.whatsapp_phone_number_id.isdigit()
            or not self.whatsapp_business_account_id.isdigit()
            or not re.fullmatch(r"v[0-9]+[.][0-9]+", self.whatsapp_api_version)
            or not self.storefront_origin.startswith("https://")
        ):
            raise ValueError(
                "Live chat requires configured Meta credentials, HTTPS storefront and disabled simulator"
            )
        return self


settings = Settings()
