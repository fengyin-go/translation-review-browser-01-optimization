"""翻译质量分析路由：供前端调用的分析端点。

集成 AI 引擎能力：
- POST /api/analysis/detect - 执行错误检测
- POST /api/analysis/score - 执行质量评分
- POST /api/analysis/align - 执行句对齐
- POST /api/analysis/term-check - 执行术语一致性检查
- POST /api/analysis/validate - 执行语种合规校验
- POST /api/analysis/full - 执行完整分析（对齐+错误检测+评分+术语检查）
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.engine.alignment import Aligner
from app.engine.error_detector import ErrorDetector, ErrorType
from app.engine.scoring import QualityScorer
from app.engine.terminology import TermChecker
from app.engine.lang_validator import LangValidator

router = APIRouter(prefix="/api/analysis", tags=["翻译质量分析"])

aligner = Aligner()
scorer = QualityScorer()


class TranslationInput(BaseModel):
    source_text: str = Field(min_length=1, description="原文文本")
    target_text: str = Field(min_length=1, description="译文文本")
    lang_pair: str = Field(default="zh-en", description="语种对标识")
    source_paragraphs: list[str] | None = None
    target_paragraphs: list[str] | None = None


class DetectResponse(BaseModel):
    total_errors: int
    error_summary: dict[str, int]
    total_deduction: float
    errors: list[dict[str, Any]]


class ScoreResponse(BaseModel):
    total_score: float
    grade: str
    grade_label: str
    passed: bool
    total_errors: int
    dimensions: list[dict[str, Any]]


class AlignResponse(BaseModel):
    pairs: list[dict[str, Any]]
    total_score: float
    source_count: int
    target_count: int
    matched_count: int


class TermCheckResponse(BaseModel):
    total_terms: int
    terms_in_source: int
    violations_count: int
    violations: list[dict[str, Any]]
    compliance_rate: float


class ValidateResponse(BaseModel):
    valid: bool
    pair_code: str
    character_check: dict[str, Any]
    length_check: dict[str, Any]
    punctuation_check: dict[str, Any]
    issues_found: int


class FullAnalysisResponse(BaseModel):
    alignment: dict[str, Any]
    errors: dict[str, Any]
    score: dict[str, Any]
    terminology: dict[str, Any]
    validation: dict[str, Any]
    summary: dict[str, Any]


def _build_term_checker() -> TermChecker:
    """从术语字典数据构建术语检查器。"""
    from app.store import store

    checker = TermChecker()
    rows = store.rows("term_dict")
    for row in rows:
        if row.get("status") == "已确认":
            source = row.get("术语原文", "")
            target = row.get("术语译文", "")
            if source and target:
                checker.add_term(source, target)
    return checker


@router.post("/detect", response_model=DetectResponse)
def detect_errors(item: TranslationInput) -> DetectResponse:
    """检测译文中的翻译错误。"""
    try:
        term_checker = _build_term_checker()
        detector = ErrorDetector(term_checker=term_checker)
        result = detector.detect_with_paragraphs(item.source_text, item.target_text)
        return DetectResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"错误检测失败: {str(e)}")


@router.post("/score", response_model=ScoreResponse)
def score_translation(item: TranslationInput) -> ScoreResponse:
    """对译文进行质量评分。"""
    try:
        term_checker = _build_term_checker()
        detector = ErrorDetector(term_checker=term_checker)
        errors = detector.detect(item.source_text, item.target_text)
        result = scorer.analyze_with_report(errors, item.source_text, item.target_text)
        return ScoreResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"评分失败: {str(e)}")


@router.post("/align", response_model=AlignResponse)
def align_translation(item: TranslationInput) -> AlignResponse:
    """执行原文-译文句子对齐。"""
    try:
        result = aligner.segment_and_align({
            "source": item.source_text,
            "target": item.target_text,
            "source_paragraphs": item.source_paragraphs,
            "target_paragraphs": item.target_paragraphs,
        })
        return AlignResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"句对齐失败: {str(e)}")


@router.post("/term-check", response_model=TermCheckResponse)
def check_terminology(item: TranslationInput) -> TermCheckResponse:
    """执行术语一致性检查。"""
    try:
        checker = _build_term_checker()
        result = checker.full_check(item.source_text, item.target_text)
        return TermCheckResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"术语检查失败: {str(e)}")


@router.post("/validate", response_model=ValidateResponse)
def validate_translation(item: TranslationInput) -> ValidateResponse:
    """执行语种合规校验。"""
    try:
        validator = LangValidator()
        result = validator.full_validation(
            item.source_text, item.target_text, item.lang_pair,
        )
        return ValidateResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"语种校验失败: {str(e)}")


@router.post("/full", response_model=FullAnalysisResponse)
def full_analysis(item: TranslationInput) -> FullAnalysisResponse:
    """执行完整翻译质量分析。"""
    try:
        alignment = aligner.segment_and_align({
            "source": item.source_text,
            "target": item.target_text,
            "source_paragraphs": item.source_paragraphs,
            "target_paragraphs": item.target_paragraphs,
        })

        term_checker = _build_term_checker()
        detector = ErrorDetector(term_checker=term_checker)
        errors_result = detector.detect_with_paragraphs(
            item.source_text, item.target_text,
        )

        errors = detector.detect(item.source_text, item.target_text)
        score_result = scorer.analyze_with_report(
            errors, item.source_text, item.target_text,
        )

        term_result = term_checker.full_check(item.source_text, item.target_text)

        validator = LangValidator()
        validation_result = validator.full_validation(
            item.source_text, item.target_text, item.lang_pair,
        )

        summary = {
            "alignment_score": alignment.get("total_score", 0),
            "error_count": errors_result.get("total_errors", 0),
            "quality_score": score_result.get("total_score", 0),
            "grade": score_result.get("grade", "N/A"),
            "passed": score_result.get("passed", False),
            "term_compliance": term_result.get("compliance_rate", 100),
            "validation_passed": validation_result.get("valid", False),
        }

        return FullAnalysisResponse(
            alignment=alignment,
            errors=errors_result,
            score=score_result,
            terminology=term_result,
            validation=validation_result,
            summary=summary,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"完整分析失败: {str(e)}")