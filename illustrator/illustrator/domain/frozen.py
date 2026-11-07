from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    """Every domain value: immutable, and refusing any field it does not declare."""

    model_config = ConfigDict(frozen=True, extra="forbid")
