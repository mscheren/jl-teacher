"""Errors shared by everything that calls a model."""


class LLMError(RuntimeError):
    """The model returned no usable answer or the API failed. The message is safe to show to users."""


class QuotaError(LLMError):
    """The quota of the API key is exhausted or it has no credit."""


class UnusableAnswerError(LLMError):
    """The answer does not have the requested structure."""


class InvalidRequestError(LLMError):
    """The API rejected the content of the request. `body` is its response."""

    def __init__(self, message: str, body: str):
        super().__init__(message)
        self.body = body
