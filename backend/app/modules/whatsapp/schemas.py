from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Choice(Strict):
    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=24)
    description: str = Field(default="", max_length=72)


class Content(Strict):
    kind: Literal[
        "text",
        "image",
        "document",
        "button",
        "row",
        "unsupported",
        "buttons",
        "list",
        "template",
    ] = "text"
    text: str = Field(default="", max_length=4096, pattern=r"^[^\x00]*$")
    choices: list[Choice] = Field(default_factory=list, max_length=10)
    media: str | None = Field(default=None, max_length=2048)
    receipt_order: str | None = Field(default=None, pattern="^[0-9A-F]{32}$")
    reply_to: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def validate_content(self):
        if self.kind in ("button", "row") and len(self.text) > 256:
            raise ValueError("Invalid action")
        if self.media and self.kind not in ("image", "document"):
            raise ValueError("Unexpected attachment")
        if self.kind in ("image", "document"):
            if not self.media or len(self.text) > 1024:
                raise ValueError("Invalid attachment")
        elif not self.text and self.kind != "unsupported":
            raise ValueError("Empty message")
        if self.kind in ("buttons", "list"):
            if (
                len(self.text) > 1024
                or not self.choices
                or len({c.id for c in self.choices}) != len(self.choices)
            ):
                raise ValueError("Invalid menu")
            if self.kind == "buttons" and (
                len(self.choices) > 3 or any(len(c.title) > 20 for c in self.choices)
            ):
                raise ValueError("Invalid buttons")
        elif self.choices:
            raise ValueError("Unexpected menu")
        return self


class Incoming(Strict):
    provider: Literal["mock", "meta"]
    business: str = Field(min_length=1, max_length=64)
    sender: str = Field(min_length=1, max_length=64)
    external: str = Field(min_length=1, max_length=256, pattern=r"^[^\x00]+$")
    stamp: AwareDatetime
    content: Content

    @model_validator(mode="after")
    def incoming_only(self):
        if self.content.receipt_order or self.content.kind in (
            "buttons",
            "list",
            "template",
        ):
            raise ValueError("Invalid incoming type")
        return self
