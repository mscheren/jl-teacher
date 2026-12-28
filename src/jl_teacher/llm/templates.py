"""Prompts from the templates in the folder `prompts`: one folder per function.

`shared` contains common parts, `answer_format` the instructions for models that cannot be forced to a structure.
"""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

PROMPTS_DIR = Path(__file__).parent / "prompts"
SUFFIX = ".j2"

_environment = Environment(
    loader=FileSystemLoader(PROMPTS_DIR),
    undefined=StrictUndefined,
    trim_blocks=True,  # also joins a line that ends with a comment with the next one
    lstrip_blocks=True,
    keep_trailing_newline=True,  # so that the line after an include starts on its own line
    autoescape=False,  # noqa: S701  # nosec B701 - the text is for the model, not for a browser
)


def render_prompt(name: str, **values: Any) -> str:
    """The text of a prompt.

    Args:
        name: Folder and name of the template, for example `correction/retry`.
        **values: The values that the template uses. They are inserted as text and never executed.

    Returns:
        The text without the line break at the end of the file.

    Raises:
        jinja2.UndefinedError: If the template uses a value that is missing.
        jinja2.TemplateNotFound: If there is no such template.
    """
    return _environment.get_template(name + SUFFIX).render(values).removesuffix("\n")
