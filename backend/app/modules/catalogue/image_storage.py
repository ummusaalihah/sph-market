"""Cloudflare R2 storage for public product images."""

import asyncio
import re
from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image, UnidentifiedImageError

from app.core.config import Settings

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {
    "image/jpeg": ("jpg", "JPEG"),
    "image/png": ("png", "PNG"),
    "image/webp": ("webp", "WEBP"),
}
MAX_IMAGE_PIXELS = 16_000_000


def validate_image(data: bytes, content_type: str | None) -> str:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be between 1 byte and 5 MiB")
    image_type = IMAGE_TYPES.get(content_type or "")
    if image_type is None:
        raise ValueError("Upload a JPEG, PNG, or WebP image matching its content type")
    try:
        with Image.open(BytesIO(data)) as image:
            if (
                image.format != image_type[1]
                or image.width * image.height > MAX_IMAGE_PIXELS
            ):
                raise ValueError("Image type or dimensions are invalid")
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Image data is invalid") from exc
    return image_type[0]


class R2ImageStore:
    def __init__(self, settings: Settings, *, thumbnail=False):
        required = (
            settings.r2_account_id,
            settings.r2_bucket_name,
            settings.r2_access_key_id,
            settings.r2_secret_access_key,
            settings.r2_public_base_url,
        )
        public = urlsplit(settings.r2_public_base_url)
        if (
            not all(required)
            or re.fullmatch(r"[a-fA-F0-9]{32}", settings.r2_account_id) is None
            or public.scheme != "https"
            or not public.hostname
            or public.username
            or public.password
            or public.query
            or public.fragment
        ):
            raise ValueError("R2 product image storage is not configured")
        import boto3
        from botocore.config import Config

        self.bucket = settings.r2_bucket_name
        self.public_base_url = settings.r2_public_base_url.rstrip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                connect_timeout=1 if thumbnail else 5,
                read_timeout=2 if thumbnail else 20,
                retries={"max_attempts": 0 if thumbnail else 2},
            ),
        )

    def public_url(self, key: str) -> str:
        return f"{self.public_base_url}/{key}"

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl="public, max-age=31536000, immutable",
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)
