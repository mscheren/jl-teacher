"""Errors shared by everything that calls a model."""

from jl_teacher.catalogue import UserError, UserText


class LLMError(UserError):
    """The model returned no usable answer or the API failed."""


class QuotaError(LLMError):
    """The quota of the API key is exhausted or it has no credit."""


class UnusableAnswerError(LLMError):
    """The answer does not have the requested structure."""


class InvalidRequestError(LLMError):
    """The API rejected the content of the request. `body` is its response."""

    def __init__(self, text: UserText, body: str):
        super().__init__(text)
        self.body = body
