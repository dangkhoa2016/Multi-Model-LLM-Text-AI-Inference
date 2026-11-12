"""Strict input/output schemas; no executable SQL or arbitrary tools."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Purpose(str, Enum):
    general_chat = "general_chat"
    query_planning = "query_planning"
    report_narration = "report_narration"
    comparison = "comparison"


class Message(StrictModel):
    role: Literal["system", "user", "assistant"]
    content: StrictStr = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def safe_text(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\n\r\t" for char in value) or "\x7f" in value:
            raise ValueError("Control characters not permitted")
        if "\x00" in value:
            raise ValueError("NUL not permitted")
        return value


class GenerationContext(StrictModel):
    locale: Literal["en", "vi"] = "en"
    today: date
    timezone: Literal["Asia/Ho_Chi_Minh", "UTC"]

    @field_validator("today", mode="before")
    @classmethod
    def iso_day(cls, value):
        return parse_iso_date(value)


class ModelConfig(StrictModel):
    temperature: StrictFloat | StrictInt = Field(default=0, ge=0, le=2)
    top_p: StrictFloat | StrictInt = Field(default=1, gt=0, le=1)
    max_output_tokens: StrictInt = Field(default=512, ge=1)
    stop: list[StrictStr] = Field(default_factory=list)


class ResponseFormat(StrictModel):
    type: Literal["text", "json_schema"] = "text"
    schema_id: Literal["finance_query_plan_v1", "finance_report_plan_v1"] | None = None

    @model_validator(mode="after")
    def consistent(self) -> ResponseFormat:
        if (self.type == "json_schema") != (self.schema_id is not None):
            raise ValueError("schema_id required if and only if type=json_schema")
        return self


def validate_shared_generation_rules(
    purpose: Purpose, messages: list[Message],
    response_format: ResponseFormat, context: GenerationContext | None,
) -> None:
    """Generation and benchmark share the same minimum request contract."""
    if not any(message.role == "user" for message in messages):
        raise ValueError("A user message is required")
    if purpose == Purpose.query_planning:
        if response_format.schema_id != "finance_query_plan_v1" or context is None:
            raise ValueError("Query planning requires strict plan schema and explicit date context")
    if purpose == Purpose.report_narration and context is None:
        raise ValueError("Report narration requires explicit date context")


class GenerationRequest(StrictModel):
    request_id: UUID
    model: str = Field(min_length=3, max_length=64, pattern=r"^[a-z0-9_]+$")
    purpose: Purpose = Purpose.general_chat
    messages: list[Message] = Field(min_length=1)
    response_format: ResponseFormat = Field(default_factory=ResponseFormat)
    generation_config: ModelConfig = Field(default_factory=ModelConfig, alias="model_config")
    context: GenerationContext | None = None

    @model_validator(mode="after")
    def check_constraints(self) -> GenerationRequest:
        validate_shared_generation_rules(
            self.purpose, self.messages, self.response_format, self.context,
        )
        return self


class BenchmarkRequest(StrictModel):
    request_id: UUID
    purpose: Purpose = Purpose.comparison
    models: list[str] = Field(min_length=2)
    messages: list[Message] = Field(min_length=1)
    response_format: ResponseFormat = Field(default_factory=ResponseFormat)
    generation_config: ModelConfig = Field(default_factory=ModelConfig, alias="model_config")
    model_configs: dict[str, ModelConfig] = Field(default_factory=dict)
    context: GenerationContext | None = None
    opt_in: StrictBool

    @field_validator("opt_in")
    @classmethod
    def require_explicit_opt_in(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Benchmark requires explicit JSON boolean true")
        return value
    max_gpu_seconds: StrictInt = Field(ge=1)

    @model_validator(mode="after")
    def check_models(self) -> BenchmarkRequest:
        if len(set(self.models)) != len(self.models):
            raise ValueError("Benchmark model list must be unique")
        if any(key not in self.models for key in self.model_configs):
            raise ValueError("Model config overrides must only target selected model IDs")
        validate_shared_generation_rules(
            self.purpose, self.messages, self.response_format, self.context,
        )
        return self


class DatePeriod(StrictModel):
    from_date: date
    to_date: date

    @field_validator("from_date", "to_date", mode="before")
    @classmethod
    def iso_day(cls, value):
        return parse_iso_date(value)

    @model_validator(mode="after")
    def valid_period(self) -> DatePeriod:
        if self.from_date > self.to_date or (self.to_date - self.from_date).days > 3652:
            raise ValueError("Invalid or excessive date range")
        return self


_AMOUNT_PATTERN = re.compile(r"^(0|[1-9]\d{0,14})(\.\d{1,4})?$")


def parse_iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Date must be ISO YYYY-MM-DD string")
    parsed = date.fromisoformat(value)
    if not 1900 <= parsed.year <= 2100:
        raise ValueError("Date outside supported range")
    return parsed


class FinanceFilters(StrictModel):
    kind: Literal["income", "expense"] | None = None
    from_date: date | None = None
    to_date: date | None = None
    tag_keys: list[str] = Field(default_factory=list, max_length=50)
    amount_min: str | None = None
    amount_min_inclusive: StrictBool | None = None
    amount_max: str | None = None
    amount_max_inclusive: StrictBool | None = None

    @field_validator("from_date", "to_date", mode="before")
    @classmethod
    def iso_day(cls, value):
        return parse_iso_date(value) if value is not None else None

    @field_validator("tag_keys")
    @classmethod
    def valid_tags(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", v) for v in values):
            raise ValueError("Tag keys must match an explicit workspace tag")
        return values

    @model_validator(mode="after")
    def validate_bounds(self) -> FinanceFilters:
        if (self.from_date is None) != (self.to_date is None):
            raise ValueError("Both from_date and to_date must be supplied")
        if self.from_date is not None and self.to_date is not None and self.from_date > self.to_date:
            raise ValueError("Invalid dates")
        for amount, inclusive in ((self.amount_min, self.amount_min_inclusive),
                                  (self.amount_max, self.amount_max_inclusive)):
            if (amount is None) != (inclusive is None):
                raise ValueError("Amount comparison needs explicit inclusive/exclusive")
            if amount is not None and not _AMOUNT_PATTERN.fullmatch(amount):
                raise ValueError("Amount must be a nonnegative decimal string")
        if self.amount_min is not None and self.amount_max is not None:
            try:
                lower, upper = Decimal(self.amount_min), Decimal(self.amount_max)
                if lower > upper or (lower == upper and (not self.amount_min_inclusive or not self.amount_max_inclusive)):
                    raise ValueError("Amount range is empty or reversed")
            except InvalidOperation as exc:
                raise ValueError("Invalid amount") from exc
        return self


class FinanceSort(StrictModel):
    field: Literal["amount", "transaction_date"] = "transaction_date"
    direction: Literal["asc", "desc"] = "desc"


class FinanceQueryPlan(StrictModel):
    schema_version: Literal["finance_query_plan_v1"]
    intent: Literal["filter_transactions"]
    filters: FinanceFilters
    sort: FinanceSort = Field(default_factory=FinanceSort)
    limit: StrictInt = Field(default=100, ge=1, le=200)
    requires_clarification: StrictBool

    @model_validator(mode="after")
    def no_fake_filters_when_unclear(self):
        if self.requires_clarification and any((
            self.filters.kind is not None,
            self.filters.from_date is not None,
            bool(self.filters.tag_keys),
            self.filters.amount_min is not None,
            self.filters.amount_max is not None,
        )):
            raise ValueError("Clarification-required plan cannot assert uncertain filters")
        return self


class FinanceReportPlan(StrictModel):
    schema_version: Literal["finance_report_plan_v1"]
    period: DatePeriod
    compare_period: DatePeriod | None = None
    metrics: list[Literal[
        "income", "expense", "net", "transaction_count", "tag_breakdown",
        "daily_trend", "monthly_trend",
    ]] = Field(min_length=1, max_length=7)
    group_by: Literal["day", "month", "tag"] | None = None
    scope: Literal["confirmed_effective"]
    formats: list[Literal["table", "chart", "csv", "narrative"]] = Field(min_length=1, max_length=4)
    requires_clarification: StrictBool = False


SCHEMA_VALIDATORS: dict[str, type[BaseModel]] = {
    "finance_query_plan_v1": FinanceQueryPlan,
    "finance_report_plan_v1": FinanceReportPlan,
}


def validate_structured_output(schema_id: str, value: object) -> dict:
    """Gateway validates independently; Rails MUST validate again before read-only execution."""
    validator = SCHEMA_VALIDATORS.get(schema_id)
    if validator is None:
        raise ValueError("Unsupported schema")
    return validator.model_validate(value).model_dump(mode="json")
