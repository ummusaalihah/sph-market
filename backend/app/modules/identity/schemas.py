from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.identity.security import validate_password


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password(value)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=1, max_length=50)
    email: str = Field(max_length=254)
    password: str
    role_id: UUID

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if "@" in value or not value.strip():
            raise ValueError("Username cannot contain @ or be blank.")
        return value.strip()

    @field_validator("password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password(value)


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    username: str | None = Field(default=None, min_length=1, max_length=50)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("username", "email", "full_name")
    @classmethod
    def validate_details(cls, value: str) -> str:
        if value is None or not value.strip():
            raise ValueError("Field must not be blank or null.")
        return value.strip()

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if "@" in value:
            raise ValueError("Username cannot contain @.")
        return value


class RoleChangeRequest(BaseModel):
    role_id: UUID


class StatusChangeRequest(BaseModel):
    is_active: bool
    reason: str | None = Field(default=None, max_length=500)


class ResetPasswordRequest(BaseModel):
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password(value)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    username: str
    email: str
    is_active: bool
    role: str
    permissions: list[str]


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    limit: int
    offset: int
