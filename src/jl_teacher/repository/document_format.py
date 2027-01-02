"""Format of sessions as documents: independent of the database, no local ids, images only by their hash.

Documents come from a cloud storage or an imported file and are untrusted input.
"""

import hashlib
import json
from collections.abc import Iterable
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from jl_teacher.repository.points import State
from jl_teacher.repository.sessions import Kind
from jl_teacher.repository.validation import (
    TIME,
    UID,
    check_correction,
    check_help,
    check_lookup,
    check_render,
    check_summary,
)

# New in 2: summaries of conversations, 3: help, 4: points, 5: rejected corrections, 6: wrong words, misheard messages
FORMAT: Literal[6] = 6
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
MAX_IMAGE_BYTES = 100 * 1024 * 1024  # devices can have different limits for uploads

Version = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Time = Annotated[str, Field(pattern=f"^{TIME.pattern}$")]
Uid = Annotated[str, Field(pattern=f"^{UID.pattern}$")]


class DocumentError(ValueError):
    """The document is damaged or does not follow the rules."""


class NewerFormatError(DocumentError):
    """The document was written by a newer version of the app."""


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class MessagePart(_Part):
    """A chat message."""

    role: Literal["user", "assistant"]
    content: str
    created_at: Time
    images: list[Sha256]
    help: Annotated[dict[str, Any], AfterValidator(check_help)] | None = None  # missing in older documents
    is_misheard: bool = False  # missing in older documents

    @model_validator(mode="after")
    def _check_misheard(self) -> Self:
        if self.is_misheard and self.role != "user":
            raise ValueError("Only a message of the learner can be misheard.")
        return self

    @model_serializer(mode="wrap")
    def _without_later_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave fields without a value out, see `SessionDocument._without_later_parts`."""
        content: dict[str, Any] = handler(self)
        for name in ("help", "is_misheard"):
            if not content[name]:
                del content[name]
        return content


class RenderPart(_Part):
    """The image of a Kanji session and what was recognized on it."""

    image: Sha256
    result: Annotated[dict[str, Any], AfterValidator(check_render)]
    created_at: Time


class CorrectionPart(_Part):
    """The text of a correction session."""

    text: str
    result: Annotated[dict[str, Any], AfterValidator(check_correction)]
    created_at: Time


class LookupPart(_Part):
    """The search of a dictionary session."""

    query: str
    result: Annotated[dict[str, Any], AfterValidator(check_lookup)]
    created_at: Time


class ImpressionPart(_Part):
    """The content of an impression."""

    source: Literal["photo", "text", "voice"]
    text: str
    note: str
    revision: Annotated[int, Field(ge=1, lt=2**31)]
    created_at: Time


class SituationPart(_Part):
    """The situation of a conversation."""

    scenario: str
    learner_role: str
    partner_role: str


class SummaryPart(_Part):
    """The summary of a closed conversation."""

    result: Annotated[dict[str, Any], AfterValidator(check_summary)]
    created_at: Time


class PointPart(_Part):
    """What the learner said about a point of the learning focus."""

    topic: str
    example: str
    state: State
    created_at: Time


class SessionDocument(_Part):
    """The content of a session."""

    uid: Uid
    kind: Annotated[Kind, Field(strict=False)]
    name_source: Literal["default", "inferred", "user"]
    name: str
    created_at: Time
    updated_at: Time
    messages: list[MessagePart]
    render: RenderPart | None
    correction: CorrectionPart | None
    lookup: LookupPart | None
    situation: SituationPart | None
    summary: SummaryPart | None = None  # missing in older documents
    impression: ImpressionPart | None
    point: PointPart | None = None  # missing in older documents

    @field_validator("name")
    @classmethod
    def _check_name(cls, name: str, info: ValidationInfo) -> str:
        """Only a session without a name of its own has an empty one."""
        if info.data.get("name_source") == "default":
            return ""  # older documents contain a placeholder
        if not name:
            raise ValueError("The name is empty.")
        return name

    @model_validator(mode="after")
    def _check_impression(self) -> Self:
        """An impression has its content, a photo has its image, and other functions have neither."""
        is_photo = self.render is not None and self.render.result["status"] in ("unread", "read")
        if (self.kind == Kind.IMPRESSION) != (self.impression is not None):
            raise ValueError("The impression does not fit the kind.")
        if (self.impression is not None and self.impression.source == "photo") != is_photo:
            raise ValueError("The image does not fit the kind.")
        if self.impression and self.render and not is_photo:
            raise ValueError("The impression has an image of another function.")
        if self.impression and not self.impression.text and not is_photo:
            raise ValueError("The impression is empty.")
        return self

    @model_validator(mode="after")
    def _check_summary(self) -> Self:
        """Only a conversation with messages can be closed."""
        if self.summary and (self.kind != Kind.CONVERSATION or not self.messages):
            raise ValueError("The summary does not fit the session.")
        return self

    @model_validator(mode="after")
    def _check_point(self) -> Self:
        """Only an assessed point has the content of one."""
        if (self.kind == Kind.POINT) != (self.point is not None):
            raise ValueError("The point does not fit the kind.")
        return self

    @model_serializer(mode="wrap")
    def _without_later_parts(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave missing later parts out, because another hash of an unchanged session looks like a change to sync."""
        content: dict[str, Any] = handler(self)
        for name in ("summary", "point"):
            if content[name] is None:
                del content[name]
        return content

    def content_hash(self) -> str:
        """Identify the content.

        Returns:
            The SHA-256 hash, which is the same for equal content on every device.
        """
        content = json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(content.encode()).hexdigest()

    def images(self) -> set[str]:
        """The images of the session.

        Returns:
            The hashes, each one once.
        """
        images = {image for message in self.messages for image in message.images}
        return images | {self.render.image} if self.render else images


class StoredDocument(_Part):
    """A version of a session as it is stored in the cloud."""

    format: Literal[1, 2, 3, 4, 5, 6]
    history: list[Version]  # ids of all versions before this one
    session: SessionDocument

    def to_bytes(self) -> bytes:
        """The content of the file.

        Returns:
            The JSON in UTF-8.
        """
        return self.model_dump_json().encode()


def parse_document(data: bytes) -> StoredDocument:
    """Check a document from the cloud.

    Args:
        data: The content of the file.

    Returns:
        The validated document.

    Raises:
        NewerFormatError: If this version of the app is too old for it.
        DocumentError: If it is invalid.
    """
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentError("The document is too large.")
    try:
        content = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise DocumentError("The document is damaged.") from exc
    number = content.get("format") if isinstance(content, dict) else None
    if isinstance(number, int) and number > FORMAT:
        raise NewerFormatError("The document was written by a newer version of the app.")
    try:
        document = StoredDocument.model_validate_json(data)
    except ValidationError as exc:
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors()[:3])
        raise DocumentError(f"The document is invalid: {fields}") from exc
    if document.session.render and document.session.render.result["status"] == "unread":
        raise DocumentError("The photo was not read yet.")
    return document


def stored(session: SessionDocument, history: Iterable[str]) -> StoredDocument:
    """A version of a session with the ids of the versions before it.

    Args:
        session: The content of the session.
        history: The ids of the earlier versions.

    Returns:
        The document for the storage.
    """
    return StoredDocument(format=FORMAT, history=sorted(history), session=session)


def version_id(parents: list[str], content_hash: str) -> str:
    """The id of a version.

    It depends on the previous versions, because a content can be repeated, for example if a name is changed back.

    Args:
        parents: The ids of the versions that this one replaces, the newest first.
        content_hash: The hash of the content.

    Returns:
        The id with 32 hexadecimal digits.
    """
    return hashlib.sha256(json.dumps([parents, content_hash]).encode()).hexdigest()[:32]
