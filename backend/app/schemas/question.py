from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

QUESTION_TYPES = ("mcq", "short", "long")
DIFFICULTIES = ("easy", "medium", "hard")
STATUSES = ("draft", "active")
# The language a school actually teaches in. Stored per question so one paper
# can never mix the two; the school's own medium is only the DEFAULT new
# questions inherit, so an Urdu-medium teacher never has to pick it.
MEDIUMS = ("english", "urdu")


def _clean_medium(value: str | None) -> str | None:
    """Normalise and validate an optional medium (None = take the school's)."""
    if value is None:
        return value
    cleaned = value.strip().lower()
    if cleaned not in MEDIUMS:
        raise ValueError(f"medium must be one of {MEDIUMS}")
    return cleaned


class QuestionOptionIn(BaseModel):
    """One MCQ choice on the way in. Exactly one must be correct."""

    option_text: str = Field(min_length=1, max_length=2000)
    is_correct: bool = False


class QuestionOptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    option_text: str
    is_correct: bool
    position: int


class QuestionCreate(BaseModel):
    class_id: int
    subject_id: int
    chapter: str = Field(min_length=1, max_length=150)
    question_type: str = "mcq"
    question_text: str = Field(min_length=1, max_length=5000)
    difficulty: str = "medium"
    marks: int = Field(default=1, ge=1, le=100)
    answer_text: str | None = Field(default=None, max_length=5000)
    status: str = "active"
    # None = inherit the school's instruction medium (the API resolves it).
    medium: str | None = None
    options: list[QuestionOptionIn] = Field(default_factory=list)

    @field_validator("medium")
    @classmethod
    def _medium_value(cls, value: str | None) -> str | None:
        return _clean_medium(value)

    @field_validator("chapter")
    @classmethod
    def _chapter_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("chapter must not be blank")
        return cleaned

    @field_validator("question_text")
    @classmethod
    def _text_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question_text must not be blank")
        return cleaned

    @field_validator("question_type")
    @classmethod
    def _type(cls, value: str) -> str:
        if value not in QUESTION_TYPES:
            raise ValueError(f"question_type must be one of {QUESTION_TYPES}")
        return value

    @field_validator("difficulty")
    @classmethod
    def _difficulty(cls, value: str) -> str:
        if value not in DIFFICULTIES:
            raise ValueError(f"difficulty must be one of {DIFFICULTIES}")
        return value

    @field_validator("status")
    @classmethod
    def _status(cls, value: str) -> str:
        if value not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        return value

    @field_validator("options")
    @classmethod
    def _options(cls, value: list[QuestionOptionIn], info) -> list[QuestionOptionIn]:
        qtype = info.data.get("question_type", "mcq")
        if qtype == "mcq":
            if len(value) < 2:
                raise ValueError("an MCQ needs at least 2 options")
            correct = sum(1 for option in value if option.is_correct)
            if correct != 1:
                raise ValueError("an MCQ needs exactly 1 correct option")
        elif value:
            raise ValueError("only MCQ questions may carry options")
        return value


class QuestionUpdate(BaseModel):
    """Partial edit. Options, when present, replace the whole option set."""

    chapter: str | None = None
    question_type: str | None = None
    question_text: str | None = None
    difficulty: str | None = None
    marks: int | None = Field(default=None, ge=1, le=100)
    answer_text: str | None = None
    status: str | None = None
    medium: str | None = None
    options: list[QuestionOptionIn] | None = None

    @field_validator("medium")
    @classmethod
    def _medium_value(cls, value: str | None) -> str | None:
        return _clean_medium(value)

    @field_validator("chapter")
    @classmethod
    def _chapter(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("chapter must not be blank")
        return cleaned

    @field_validator("question_text")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question_text must not be blank")
        return cleaned

    @field_validator("question_type")
    @classmethod
    def _type(cls, value: str | None) -> str | None:
        if value is not None and value not in QUESTION_TYPES:
            raise ValueError(f"question_type must be one of {QUESTION_TYPES}")
        return value

    @field_validator("difficulty")
    @classmethod
    def _difficulty(cls, value: str | None) -> str | None:
        if value is not None and value not in DIFFICULTIES:
            raise ValueError(f"difficulty must be one of {DIFFICULTIES}")
        return value

    @field_validator("status")
    @classmethod
    def _status(cls, value: str | None) -> str | None:
        if value is not None and value not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        return value


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    class_id: int
    subject_id: int
    chapter: str
    question_type: str
    question_text: str
    difficulty: str
    marks: int
    answer_text: str | None
    status: str
    medium: str
    created_by_user_id: int | None
    options: list[QuestionOptionOut] = Field(default_factory=list)


class SnapshotOptionOut(BaseModel):
    """One MCQ choice as stored on a generated paper (no ids, no positions)."""

    text: str
    is_correct: bool = False


class ChapterCount(BaseModel):
    """How many ACTIVE questions exist for one chapter, per type."""

    chapter: str
    mcq: int = 0
    short: int = 0
    long: int = 0

    @property
    def total(self) -> int:
        return self.mcq + self.short + self.long


class AvailabilityOut(BaseModel):
    """Pre-flight answer for the config screen: what could this paper draw?"""

    class_id: int
    subject_id: int
    # The medium these counts were taken in - the caller asked for one.
    medium: str
    chapters: list[ChapterCount] = Field(default_factory=list)
    total_mcq: int = 0
    total_short: int = 0
    total_long: int = 0


class PaperGenerateIn(BaseModel):
    class_id: int
    subject_id: int
    title: str = Field(min_length=1, max_length=200)
    chapters: list[str] = Field(min_length=1, max_length=50)
    mcq_count: int = Field(default=0, ge=0, le=200)
    short_count: int = Field(default=0, ge=0, le=200)
    long_count: int = Field(default=0, ge=0, le=200)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    # None = inherit the school's instruction medium. The DRAW filters on this,
    # so an Urdu paper can only ever pull Urdu questions out of the bank.
    medium: str | None = None

    @field_validator("medium")
    @classmethod
    def _medium_value(cls, value: str | None) -> str | None:
        return _clean_medium(value)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("chapters")
    @classmethod
    def _chapters(cls, value: list[str]) -> list[str]:
        cleaned = [c.strip() for c in value if c and c.strip()]
        if not cleaned:
            raise ValueError("at least one chapter is required")
        # Preserve order while dropping duplicates: a repeated chapter would
        # silently double-count availability and skew the distribution.
        seen: set[str] = set()
        unique: list[str] = []
        for chapter in cleaned:
            if chapter not in seen:
                seen.add(chapter)
                unique.append(chapter)
        return unique

    @model_validator(mode="after")
    def _at_least_one_question(self) -> "PaperGenerateIn":
        if self.mcq_count + self.short_count + self.long_count <= 0:
            raise ValueError("ask for at least one question")
        return self


class PaperQuestionOut(BaseModel):
    """A drawn question as it was at generation time.

    The options come back in SNAPSHOT shape ({text, is_correct}), not the
    bank's QuestionOptionOut shape, because a paper never re-reads the bank -
    that is the whole point of snapshotting.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    question_id: int | None
    position: int
    question_type: str
    chapter: str
    difficulty: str
    marks: int
    question_text: str
    answer_text: str | None
    options: list[SnapshotOptionOut] = Field(default_factory=list)


class PaperOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    class_id: int
    subject_id: int
    title: str
    chapters: list[str]
    mcq_count: int
    short_count: int
    long_count: int
    total_marks: int
    duration_minutes: int | None
    medium: str
    generated_by_user_id: int | None
    questions: list[PaperQuestionOut] = Field(default_factory=list)


class PaperListOut(BaseModel):
    """List rows carry no question payloads - the preview fetches those."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    class_id: int
    subject_id: int
    title: str
    chapters: list[str]
    mcq_count: int
    short_count: int
    long_count: int
    total_marks: int
    duration_minutes: int | None
    medium: str
    generated_by_user_id: int | None
    created_at: datetime | None = None


class PaperPatchIn(BaseModel):
    title: str | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=600)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned
