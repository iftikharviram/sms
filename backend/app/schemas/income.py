"""Schemas for the Other Income module."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class IncomeCategoryBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    is_active: bool = True


class IncomeCategoryCreate(IncomeCategoryBase):
    pass


class IncomeCategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    is_active: bool | None = None


class IncomeCategoryResponse(IncomeCategoryBase):
    id: int
    school_id: int
    is_default: bool = False
    transaction_count: int = 0
    total_amount: float = 0.0
    created_at: datetime

    model_config = {"from_attributes": True}


class IncomeTransactionBase(BaseModel):
    income_date: date
    description: str = Field(min_length=1, max_length=255)
    amount: float = Field(gt=0)
    payment_method: str = "cash"
    reference: str | None = Field(default=None, max_length=120)


class IncomeTransactionCreate(IncomeTransactionBase):
    income_category_id: int


class IncomeTransactionUpdate(BaseModel):
    income_date: date | None = None
    income_category_id: int | None = None
    description: str | None = Field(default=None, min_length=1, max_length=255)
    amount: float | None = Field(default=None, gt=0)
    payment_method: str | None = None
    reference: str | None = None


class IncomeTransactionResponse(IncomeTransactionBase):
    id: int
    school_id: int
    income_category_id: int
    category_name: str | None = None
    attachment: str | None = None
    received_by: int | None = None
    received_by_name: str | None = None
    financial_transaction_id: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
