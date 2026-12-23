"""Pydantic request and response schemas for CineBook API."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SEAT_RE = re.compile(r"^[A-L]([1-9]|1[0-6])$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clean_text(value: str) -> str:
    return " ".join(value.strip().split())


def _validate_email(value: str) -> str:
    email = value.strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address.")
    return email


class MovieCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    genre: str = Field(min_length=1, max_length=40)
    language: str = Field(min_length=1, max_length=40)
    duration_mins: int = Field(ge=30, le=360)
    rating: float = Field(default=0.0, ge=0.0, le=10.0)
    certificate: Literal["U", "UA", "A", "PG", "PG-13", "R"] = "UA"
    synopsis: str = Field(min_length=1, max_length=600)
    poster_color: str = "#b45309"
    poster_url: str | None = Field(default=None, max_length=400)

    @field_validator("title", "genre", "language", "synopsis")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("poster_color")
    @classmethod
    def validate_color(cls, value: str) -> str:
        if not HEX_COLOR_RE.match(value.strip()):
            raise ValueError("Poster color must be a 6-digit hex code.")
        return value.strip().lower()

    @field_validator("poster_url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("Poster URL must start with http:// or https://.")
        return cleaned


class ShowtimeCreate(BaseModel):
    movie_id: str = Field(min_length=1)
    screen: str = Field(min_length=1, max_length=40)
    format: Literal["2D", "3D", "IMAX", "4DX"] = "2D"
    starts_at: datetime
    price: float = Field(gt=0, le=10000)
    rows: int = Field(default=6, ge=2, le=12)
    cols: int = Field(default=8, ge=4, le=16)

    @field_validator("screen")
    @classmethod
    def clean_screen(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if not cleaned:
            raise ValueError("Screen cannot be blank.")
        return cleaned

    @field_validator("price")
    @classmethod
    def round_price(cls, value: float) -> float:
        return round(value, 2)


class BookingCreate(BaseModel):
    showtime_id: str = Field(min_length=1)
    seats: list[str] = Field(min_length=1, max_length=10)
    customer_name: str = Field(min_length=2, max_length=80)
    customer_email: str = Field(min_length=5, max_length=120)

    @field_validator("customer_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if len(cleaned) < 2:
            raise ValueError("Customer name must be at least 2 characters.")
        return cleaned

    @field_validator("customer_email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return _validate_email(value)

    @field_validator("seats")
    @classmethod
    def normalize_seats(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in value:
            seat = raw.strip().upper()
            if not SEAT_RE.match(seat):
                raise ValueError(f"Invalid seat label: {raw}")
            if seat in seen:
                raise ValueError(f"Duplicate seat selected: {seat}")
            seen.add(seat)
            normalized.append(seat)
        return sorted(normalized, key=lambda s: (s[0], int(s[1:])))


class BookingCancel(BaseModel):
    customer_email: str | None = Field(default=None, max_length=120)

    @field_validator("customer_email")
    @classmethod
    def check_optional_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _validate_email(value)
