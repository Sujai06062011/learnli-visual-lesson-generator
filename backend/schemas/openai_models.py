"""Strict response shapes sent to the OpenAI Responses API.

These stay free of free-form dictionaries so structured output can validate them.
Pipeline code maps them onto the models the rest of the app already stores.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from schemas.models import LessonContent, Storyboard


class EquationAI(BaseModel):
    expression: str
    page: int
    printed_page: int = 0
    context: str = ""


class TopicAI(BaseModel):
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
    equations: list[EquationAI] = Field(default_factory=list)
    units: list[str] = Field(default_factory=list)
    experiments: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    diagrams: list[str] = Field(default_factory=list)
    applications: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    source_paragraphs: list[str] = Field(default_factory=list)
    figure_captions: list[str] = Field(default_factory=list)


class ChapterAI(BaseModel):
    chapter_title: str
    chapter_number: int = 0
    objectives: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    topics: list[TopicAI]
    warnings: list[str] = Field(default_factory=list)


class SvgMotion(BaseModel):
    target_id: str
    property_name: str
    start_value: str
    end_value: str
    duration_ms: int = 1400
    delay_ms: int = 0


class SvgPicture(BaseModel):
    svg: str
    motions: list[SvgMotion] = Field(default_factory=list)


class SymbolSvg(BaseModel):
    symbol: str
    svg: str
    motions: list[SvgMotion] = Field(default_factory=list)


class SymbolSvgSet(BaseModel):
    symbols: list[SymbolSvg] = Field(default_factory=list)


class LessonRepair(BaseModel):
    lesson: LessonContent
    storyboard: Storyboard
    notes: list[str] = Field(default_factory=list)
