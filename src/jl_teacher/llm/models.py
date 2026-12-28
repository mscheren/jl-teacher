"""The models that a provider offers."""

import logging

import httpx2
from pydantic import BaseModel, ValidationError

from jl_teacher.catalogue import Text
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.transport import ApiTransport, Endpoint

logger = logging.getLogger(__name__)

MODELS_PATH = "models"
GEMINI_PREFIX = "models/"  # Gemini lists its models with this prefix and accepts them without it


class _Model(BaseModel):
    id: str


class _Models(BaseModel):
    data: list[_Model]


def list_models(endpoint: Endpoint, transport: httpx2.BaseTransport | None = None) -> list[str]:
    """The models that a provider offers, also those that do not fit the app.

    Args:
        endpoint: The endpoint of the provider.
        transport: Replaces the network connection.

    Returns:
        The ids in alphabetical order.

    Raises:
        LLMError: If the request fails or the answer contains no list.
    """
    response = ApiTransport(endpoint, transport).request("GET", MODELS_PATH)
    try:
        models = _Models.model_validate_json(response.content).data
    except ValidationError as exc:
        logger.error("%s returned no usable list of models: %s", endpoint.label, exc)
        raise LLMError(Text("model.no_list", provider=endpoint.label)) from exc
    return sorted({model.id.removeprefix(GEMINI_PREFIX) for model in models})
