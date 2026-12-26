"""Structured answers in the format that a model supports: request, extraction of the JSON and a second attempt."""

import json
from typing import Any

from pydantic import BaseModel, ValidationError

from jl_teacher.llm.capabilities import AnswerFormat
from jl_teacher.llm.prompts.structured import ANSWER_FORMAT, INVALID_ANSWER

Messages = list[dict[str, Any]]


def _with_schema(messages: Messages, schema: dict[str, Any]) -> Messages:
    """Add the schema to the system message. Some models accept only one, at the start."""
    text = ANSWER_FORMAT.format(schema=json.dumps(schema, ensure_ascii=False))
    if messages and messages[0]["role"] == "system":
        return [{**messages[0], "content": f"{messages[0]['content']}\n\n{text}"}, *messages[1:]]
    return [{"role": "system", "content": text}, *messages]


def format_parameters(messages: Messages, schema: type[BaseModel], answer_format: AnswerFormat) -> dict[str, Any]:
    """The parameters `messages` and `response_format` of a request for a structured answer."""
    json_schema = schema.model_json_schema()
    if answer_format == "json_schema":
        definition = {"name": schema.__name__, "strict": True, "schema": json_schema}
        return {"messages": messages, "response_format": {"type": "json_schema", "json_schema": definition}}
    parameters: dict[str, Any] = {"messages": _with_schema(messages, json_schema)}
    if answer_format == "json_object":
        parameters["response_format"] = {"type": "json_object"}
    return parameters


def extract_json(answer: str, answer_format: AnswerFormat) -> str:
    """The JSON object in an answer. Without a schema, models often put a code block or a sentence around it."""
    if answer_format == "json_schema":
        return answer
    return answer[max(answer.find("{"), 0) : answer.rfind("}") + 1]


def second_attempt(messages: Messages, answer: str, error: ValidationError) -> Messages:
    """The messages for another answer after an invalid one."""
    problems = "\n".join(
        f"- {'.'.join(map(str, problem['loc'])) or 'answer'}: {problem['msg']}"
        for problem in error.errors(include_url=False, include_input=False)
    )
    previous = [{"role": "assistant", "content": answer}] if answer else []
    return [*messages, *previous, {"role": "user", "content": INVALID_ANSWER.format(problems=problems)}]
