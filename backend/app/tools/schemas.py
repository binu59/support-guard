"""Pydantic argument schemas. The LLM may propose these; the backend validates them."""

import re

from pydantic import BaseModel, Field, field_validator


def normalize_order_number(value: str) -> str:
    cleaned = value.strip().upper()
    if not cleaned:
        raise ValueError("must not be empty")
    match = re.fullmatch(r"SG\s*-?\s*(\d+)", cleaned)
    if match:
        return f"SG-{match.group(1)}"
    return cleaned


class VerifyIdentityArgs(BaseModel):
    email: str
    order_number: str

    @field_validator("email", "order_number")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("order_number")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        return normalize_order_number(value)


class LookupOrderArgs(BaseModel):
    order_number: str

    @field_validator("order_number")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        cleaned = normalize_order_number(value)
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned


class ListCustomerOrdersArgs(BaseModel):
    pass


class CheckReturnEligibilityArgs(BaseModel):
    order_number: str
    sku: str | None = None

    @field_validator("order_number")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        cleaned = normalize_order_number(value)
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None


class ShippingAddressArgs(BaseModel):
    line1: str
    city: str
    state: str
    postal_code: str
    country: str = "US"

    @field_validator("line1", "city", "state", "postal_code", "country")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned


class ChangeAddressArgs(BaseModel):
    order_number: str
    address: ShippingAddressArgs

    @field_validator("order_number")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        cleaned = normalize_order_number(value)
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned


class SearchPoliciesArgs(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=4, ge=1, le=8)
