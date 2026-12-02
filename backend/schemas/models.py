"""Shared pipeline and API models."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class StageStatus(str, Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"
    needs_revision = "needs_revision"
    skipped = "skipped"


class ReviewStatus(str, Enum):
    approved = "APPROVED"
    needs_revision = "NEEDS_REVISION"
    human_review_required = "HUMAN_REVIEW_REQUIRED"


class Severity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


# Weights sum to 100. Topic-scoped stages are split evenly across topics.
STAGE_SPECS: list[tuple[str, str, int, bool]] = [
    ("upload", "PDF upload and validation", 4, False),
    ("extract", "PDF extraction", 10, False),
    ("analyse", "OpenAI chapter analysis", 8, False),
    ("topics", "OpenAI topic identification", 6, False),
    ("content", "OpenAI lesson content generation", 16, True),
    ("storyboard", "OpenAI storyboard generation", 12, True),
    ("review", "OpenAI scientific review", 10, True),
    ("svg", "OpenAI SVG generation", 14, True),
    ("html", "HTML template integration", 8, True),
    ("technical", "Technical validation", 4, True),
    ("browser", "Playwright browser testing", 4, True),
    ("package", "ZIP packaging", 4, False),
]

TOPIC_STAGE_IDS = [spec[0] for spec in STAGE_SPECS if spec[3]]
STAGE_WEIGHTS = {spec[0]: spec[2] for spec in STAGE_SPECS}
STAGE_NAMES = {spec[0]: spec[1] for spec in STAGE_SPECS}


class ChapterPatch(BaseModel):
    chapter_name: str = Field(min_length=1, max_length=180)


class TopicSelection(BaseModel):
    topic_ids: list[str] = Field(default_factory=list)


class WarningItem(BaseModel):
    message: str
    severity: Severity = Severity.low
    page: int | None = None


class EquationItem(BaseModel):
    expression: str
    page: int
    printed_page: int | None = None
    context: str = ""


class TopicOutline(BaseModel):
    id: str
    title: str
    subtopics: list[str] = Field(default_factory=list)
    pages: list[int] = Field(default_factory=list)
    printed_pages: list[int] = Field(default_factory=list)
    suitable_for_animation: bool = True
    animation_reason: str = ""
    requires_interactive_3d: bool = False
    key_concepts: list[str] = Field(default_factory=list)
    principles: list[str] = Field(default_factory=list)
    definitions: list[str] = Field(default_factory=list)
    equations: list[EquationItem] = Field(default_factory=list)
    units: list[str] = Field(default_factory=list)
    experiments: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    diagrams: list[str] = Field(default_factory=list)
    applications: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    source_paragraphs: list[str] = Field(default_factory=list)
    figure_captions: list[str] = Field(default_factory=list)


class ChapterAnalysis(BaseModel):
    chapter_title: str
    chapter_number: int | None = None
    grade: str
    subject: str
    objectives: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    topics: list[TopicOutline]
    warnings: list[str] = Field(default_factory=list)
    generation_mode: str = "openai"
    omitted_headings: list[str] = Field(default_factory=list)


class LessonSubstep(BaseModel):
    id: str
    heading: str
    description: str
    teacher_explanation: str = ""
    observation: str = ""
    principle: str = ""
    source_pages: list[int] = Field(default_factory=list)
    printed_pages: list[int] = Field(default_factory=list)


class LessonStep(BaseModel):
    title: str
    section_description: str
    key_point: str
    substeps: list[LessonSubstep]


class SymbolHelp(BaseModel):
    symbol: str
    meaning: str
    visual_heading: str = ""
    visual_description: str = ""


class LessonContent(BaseModel):
    topic_id: str
    title: str
    learning_objectives: list[str]
    steps: list[LessonStep]
    equation_heading: str
    equation_text: str
    symbols: list[SymbolHelp] = Field(default_factory=list)
    real_world: str = ""
    misconception: str = ""
    source_pages: list[int] = Field(default_factory=list)
    printed_pages: list[int] = Field(default_factory=list)
    generation_mode: str = "openai"


class SceneObject(BaseModel):
    name: str
    role: str = ""


class VisualPlan(BaseModel):
    family: str
    phase: int = Field(ge=0, le=8)
    left_label: str = ""
    right_label: str = ""
    show_bridge: bool = False
    show_meter: bool = False
    show_battery: bool = False
    show_electrons: bool = False
    electron_direction: Literal["left_to_right", "right_to_left", "none"] = "none"
    highlight: Literal["none", "left", "right", "bridge", "both", "equation"] = "none"
    caption: str = ""
    equation: str = ""
    callouts: list[str] = Field(default_factory=list)
    cards: list[str] = Field(default_factory=list)
    requires_interactive_3d: bool = False


class StorySlot(BaseModel):
    substep_id: str
    scene_title: str
    learning_objective: str
    scientific_explanation: str
    objects: list[SceneObject] = Field(default_factory=list)
    initial_state: str
    intermediate_states: list[str] = Field(default_factory=list)
    final_state: str
    animation: str
    labels: list[str] = Field(default_factory=list)
    arrows: list[str] = Field(default_factory=list)
    measurements: list[str] = Field(default_factory=list)
    timing_ms: int = 1600
    narration: str
    expected_observation: str
    accuracy_checklist: list[str] = Field(default_factory=list)
    source_pages: list[int] = Field(default_factory=list)
    equation: str = ""
    visual: VisualPlan


class Storyboard(BaseModel):
    topic_id: str
    title: str
    slots: list[StorySlot]


class ReviewIssue(BaseModel):
    severity: Severity
    description: str
    topic_id: str
    substep_id: str = ""
    source_page: int = 0
    suggested_correction: str = ""


class ScienceReview(BaseModel):
    topic_id: str
    status: ReviewStatus
    attempts: int = 1
    issues: list[ReviewIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SequenceAnimation(BaseModel):
    target: str
    keyframes: list[dict[str, str | float]]
    duration: int = 1400
    delay: int = 0
    easing: str = "ease-in-out"
    fill: str = "forwards"


class VisualSequence(BaseModel):
    id: str
    visualZoom: float = 1
    html: str
    css: str = ""
    variables: dict[str, int | float | str] = Field(default_factory=dict)
    animations: list[SequenceAnimation] = Field(default_factory=list)


class SymbolVisual(BaseModel):
    visualZoom: float = 1
    html: str
    css: str = ""
    animations: list[SequenceAnimation] = Field(default_factory=list)
    variables: dict[str, int | float | str] = Field(default_factory=dict)


class VisualSequences(BaseModel):
    topic_id: str
    mainSteps: list[list[VisualSequence]]
    symbolVisuals: dict[str, SymbolVisual] = Field(default_factory=dict)
    requires_interactive_3d: bool = False
    notes: list[str] = Field(default_factory=list)


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class TestReport(BaseModel):
    topic_id: str
    status: Literal["passed", "failed", "passed_with_skips"]
    content: list[CheckResult] = Field(default_factory=list)
    svg: list[CheckResult] = Field(default_factory=list)
    html: list[CheckResult] = Field(default_factory=list)
    browser_status: Literal["passed", "failed", "skipped"] = "skipped"
    browser_reason: str = ""
    console_errors: list[str] = Field(default_factory=list)
    failed_requests: list[str] = Field(default_factory=list)
    steps_visited: int = 0
    screenshots: list[str] = Field(default_factory=list)
    repairs: list[str] = Field(default_factory=list)
