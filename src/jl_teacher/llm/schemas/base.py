"""Base class of all schemas."""

from pydantic import BaseModel, ConfigDict


class StrictSchema(BaseModel):
    """Strict structured output requires `additionalProperties: false` on every object."""

    model_config = ConfigDict(json_schema_extra={"additionalProperties": False})
