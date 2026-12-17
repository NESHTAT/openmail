"""Read-time categorisation. Never rewrite a message when a rule changes."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .intelligence import categories


class Rule(BaseModel, extra="forbid"):
    field: Literal["sender", "subject", "body", "files"]
    phrase: str = Field(max_length=120)
    category: str
    enabled: bool = True

    @field_validator("phrase")
    @classmethod
    def valid_phrase(cls, value):
        phrase = value.strip()
        if len(phrase) < 2 or "\0" in phrase:
            raise ValueError("Invalid rule phrase")
        return phrase

    @field_validator("category")
    @classmethod
    def valid_category(cls, value):
        if value not in categories:
            raise ValueError("Unknown category")
        return value


class Rules(BaseModel, extra="forbid"):
    revision: int = Field(ge=0, lt=2**63 - 1)
    rules: list[Rule] = Field(max_length=40)


def apply_rules(rows, rules):
    active = [
        (i, r["field"], r["phrase"].casefold(), r["category"])
        for i, r in enumerate(rules or [], 1)
        if r["enabled"]
    ]
    if not active:
        return
    for row in rows:
        if (
            row["folder"] not in ("INBOX", "ARCHIVE")
            or row["category"]
            or row["analysis"]["category"] == "Подозрительное"
        ):
            continue
        values = {}
        for i, field, phrase, category in active:
            if field not in values:
                text = "\n".join(row[field]) if field == "files" else row[field]
                values[field] = text.casefold()
            if phrase in values[field]:
                row["rule_category"] = category
                row["rule_position"] = i
                break
