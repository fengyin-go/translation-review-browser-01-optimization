"""翻译质量评分引擎：基于扣分制的加权评分模型。

评分维度：
- 准确度（Accuracy）：40% - 错译、漏译、过译
- 术语一致性（Terminology）：25% - 术语使用是否规范
- 流畅度（Fluency）：20% - 语法、表达自然度
- 格式规范性（Format）：15% - 数字、标点、排版

满分 100 分，采用扣分制。最终得分 = 100 - sum(各项扣分 * 权重)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from app.engine.error_detector import ErrorType, TranslationError


@dataclass
class ScoreDetail:
    """单个评分维度详情。"""
    dimension: str
    weight: float
    max_score: float
    deduction: float
    actual_score: float
    error_count: int
    errors: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ScoreResult:
    """一次翻译的质量评分结果。"""
    total_score: float
    max_score: float = 100.0
    details: list[ScoreDetail] = field(default_factory=list)
    grade: str = "N/A"
    pass_threshold: float = 70.0
    passed: bool = False
    total_errors: int = 0
    total_deduction: float = 0.0
    confidence: float = 1.0

    @property
    def grade_label(self) -> str:
        """根据分数返回中文等级。"""
        if self.total_score >= 95:
            return "优秀"
        elif self.total_score >= 85:
            return "良好"
        elif self.total_score >= 70:
            return "合格"
        elif self.total_score >= 60:
            return "待改进"
        else:
            return "不合格"


class QualityScorer:
    """翻译质量评分器。

    配置性好，支持自定义评分维度和权重。
    核心算法：加权扣分制，domain errors 映射到维度。
    """

    DEFAULT_DIMENSIONS = [
        ("accuracy", "准确度", 0.40),
        ("terminology", "术语一致性", 0.25),
        ("fluency", "流畅度", 0.20),
        ("format", "格式规范", 0.15),
    ]

    ERROR_TO_DIMENSION: dict[ErrorType, str] = {
        ErrorType.OMISSION: "accuracy",
        ErrorType.MISTRANSLATION: "accuracy",
        ErrorType.OVERTRANSLATION: "accuracy",
        ErrorType.TERM_INCONSISTENCY: "terminology",
        ErrorType.FORMAT_ERROR: "format",
        ErrorType.REGISTER_ERROR: "fluency",
        ErrorType.GRAMMAR_ERROR: "fluency",
        ErrorType.PUNCTUATION_ERROR: "format",
    }

    SEVERITY_SCALE: dict[str, float] = {
        "critical": 1.0,
        "high": 0.8,
        "medium": 0.5,
        "low": 0.3,
    }

    def __init__(
        self,
        dimensions: list[tuple[str, str, float]] | None = None,
        pass_threshold: float = 70.0,
        max_score: float = 100.0,
    ):
        self.dimensions = dimensions or self.DEFAULT_DIMENSIONS
        self.pass_threshold = pass_threshold
        self.max_score = max_score
        self._dim_map = {key: (label, weight) for key, label, weight in self.dimensions}

    def score(
        self,
        errors: list[TranslationError],
        source_length: int = 0,
        target_length: int = 0,
    ) -> ScoreResult:
        """对一组翻译错误进行评。

        Args:
            errors: 检测到的翻译错误列表
            source_length: 原文长度（用于归一化）
            target_length: 译文长度（用于归一化）

        Returns:
            ScoreResult 包含总分、各维度得分和等级
        """
        dim_deductions: dict[str, float] = {}
        dim_errors: dict[str, list[dict[str, Any]]] = {}

        for dim_key in self._dim_map:
            dim_deductions[dim_key] = 0.0
            dim_errors[dim_key] = []

        for error in errors:
            dim_key = self.ERROR_TO_DIMENSION.get(error.error_type, "accuracy")
            sev_scale = self.SEVERITY_SCALE.get(error.severity, 0.5)
            weighted_deduction = error.score_deduction * sev_scale

            dim_deductions[dim_key] = dim_deductions.get(dim_key, 0.0) + weighted_deduction
            dim_errors[dim_key].append({
                "type": error.error_type.value,
                "description": error.description,
                "severity": error.severity,
                "deduction": round(weighted_deduction, 2),
            })

        total_deduction = sum(dim_deductions.values())
        length_factor = self._length_factor(source_length, target_length)
        scaled_deduction = total_deduction * length_factor
        scaled_deduction = min(scaled_deduction, self.max_score - 1)
        total_score = round(self.max_score - scaled_deduction, 2)
        total_score = max(total_score, 0.0)

        details: list[ScoreDetail] = []
        for dim_key, (label, weight) in self._dim_map.items():
            dim_max = self.max_score * weight
            dim_ded = dim_deductions.get(dim_key, 0.0)
            dim_actual = round(dim_max - dim_ded, 2)
            dim_actual = max(dim_actual, 0.0)
            details.append(ScoreDetail(
                dimension=label,
                weight=weight,
                max_score=round(dim_max, 2),
                deduction=round(dim_ded, 2),
                actual_score=dim_actual,
                error_count=len(dim_errors.get(dim_key, [])),
                errors=dim_errors.get(dim_key, []),
            ))

        grade = self._compute_grade(total_score)
        confidence = self._confidence(source_length, len(errors))

        return ScoreResult(
            total_score=total_score,
            max_score=self.max_score,
            details=details,
            grade=grade,
            pass_threshold=self.pass_threshold,
            passed=total_score >= self.pass_threshold,
            total_errors=len(errors),
            total_deduction=round(scaled_deduction, 2),
            confidence=confidence,
        )

    def _length_factor(self, source_length: int, target_length: int) -> float:
        """长度归一化因子：短文评分更严格。"""
        length = max(source_length, target_length)
        if length <= 50:
            return 1.5
        elif length <= 200:
            return 1.2
        elif length <= 1000:
            return 1.0
        elif length <= 5000:
            return 0.9
        else:
            return 0.8

    def _compute_grade(self, score: float) -> str:
        """将分数映射为等级。"""
        if score >= 95:
            return "A"
        elif score >= 85:
            return "B"
        elif score >= 70:
            return "C"
        elif score >= 60:
            return "D"
        else:
            return "F"

    def _confidence(self, length: int, error_count: int) -> float:
        """计算评分置信度。长度越大、错误越少，置信度越高。"""
        if length == 0:
            return 0.5
        base = min(1.0, math.log(max(length, 10)) / math.log(1000))
        err_penalty = min(0.5, error_count * 0.05)
        return round(max(0.3, base - err_penalty), 2)

    def analyze_with_report(
        self,
        errors: list[TranslationError],
        source_text: str = "",
        target_text: str = "",
    ) -> dict[str, Any]:
        """生成完整的分析报告。"""
        result = self.score(errors, len(source_text), len(target_text))
        return {
            "total_score": result.total_score,
            "grade": result.grade,
            "grade_label": result.grade_label,
            "passed": result.passed,
            "pass_threshold": result.pass_threshold,
            "total_errors": result.total_errors,
            "total_deduction": result.total_deduction,
            "confidence": result.confidence,
            "dimensions": [
                {
                    "name": d.dimension,
                    "weight": d.weight,
                    "max_score": d.max_score,
                    "deduction": d.deduction,
                    "actual_score": d.actual_score,
                    "error_count": d.error_count,
                    "errors": d.errors,
                }
                for d in result.details
            ],
            "errors": [
                {
                    "type": e.error_type.value,
                    "description": e.description,
                    "severity": e.severity,
                    "suggestion": e.suggestion,
                    "deduction": e.score_deduction,
                }
                for e in errors
            ],
        }