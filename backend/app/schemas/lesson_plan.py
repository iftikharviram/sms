from datetime import date, datetime

from pydantic import BaseModel


class LessonPlanBase(BaseModel):
    class_id: int
    section_id: int | None = None
    subject_id: int
    chapter: str
    topic: str | None = None
    learning_objectives: str | None = None
    planned_date: date
    status: str = "planned"
    completed_date: date | None = None
    notes: str | None = None
    # Sequence number within this class/section/subject. Optional on input:
    # blank means "give me the next one" and the endpoint assigns max+1.
    lesson_no: int | None = None
    # The homework promised for this lesson. Non-empty + status completed is
    # what publishes it to the students' To-Do list.
    planned_homework: str | None = None


class LessonPlanCreate(LessonPlanBase):
    academic_year_id: int | None = None
    teacher_id: int | None = None


class LessonPlanUpdate(BaseModel):
    class_id: int | None = None
    section_id: int | None = None
    subject_id: int | None = None
    chapter: str | None = None
    topic: str | None = None
    learning_objectives: str | None = None
    planned_date: date | None = None
    status: str | None = None
    completed_date: date | None = None
    notes: str | None = None
    lesson_no: int | None = None
    planned_homework: str | None = None


class LessonPlanResponse(LessonPlanBase):
    id: int
    school_id: int
    academic_year_id: int
    teacher_id: int
    teacher_name: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    subject_name: str | None = None
    # The homework this plan published, when it has. Lets the UI show
    # "Homework published" instead of making the teacher guess.
    homework_id: int | None = None
    homework_published: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SyllabusProgress(BaseModel):
    """Covered vs planned lessons for one subject in one class/section."""

    subject_id: int
    subject_name: str
    class_id: int
    class_name: str
    section_id: int | None = None
    section_name: str | None = None
    planned: int = 0
    completed: int = 0
    percentage: float = 0.0
