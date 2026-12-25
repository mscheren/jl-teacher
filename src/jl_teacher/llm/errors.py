"""Error shared by everything that calls a model."""


class LLMError(RuntimeError):
    """The model returned no usable answer or the API failed. The message is safe to show to users."""
