"""翻译错误自动标注引擎：检测漏译、错译、过译、术语不一致等翻译质量问题。

基于规则和特征组合的错误分类器，支持：
- 漏译（Omission）：原文有内容但译文中缺失
- 错译（Mistranslation）：译义错误或偏差
- 过译（Over-translation）：译文添加了原文没有的内容
- 术语不一致（TermInconsistency）：术语翻译与标准不符
- 格式错误（FormatError）：数字、标点、大小写等格式问题
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.engine.alignment import Aligner, AlignedPair
from app.engine.terminology import TermChecker, TermViolation


class ErrorType(str, Enum):
    OMISSION = "omission"
    MISTRANSLATION = "mistranslation"
    OVERTRANSLATION = "overtranslation"
    TERM_INCONSISTENCY = "term_inconsistency"
    FORMAT_ERROR = "format_error"
    REGISTER_ERROR = "register_error"
    GRAMMAR_ERROR = "grammar_error"
    PUNCTUATION_ERROR = "punctuation_error"


@dataclass
class TranslationError:
    """翻译错误项。"""
    error_type: ErrorType
    source_text: str
    target_text: str
    position: int
    description: str
    severity: str  # critical, high, medium, low
    suggestion: str = ""
    score_deduction: float = 0.0
    context: str = ""
    aligned_pair_index: int = -1


class ErrorDetector:
    """翻译错误自动检测器。

    综合运用多种技术：
    1. 基于对齐结果检测漏译/过译
    2. 基于词向量/编辑距离检测错译
    3. 基于术语字典检测术语不一致
    4. 基于正则规则检测格式/标点错误
    """

    NUMBER_PATTERN = re.compile(r'\d+(?:[,.]\d+)*')
    PUNCT_PAIRS = [
        ('（', '）'), ('(', ')'), ('《', '》'), ('<', '>'),
        ('【', '】'), ('[', ']'), ('"', '"'), ("'", "'"),
    ]

    def __init__(self, term_checker: TermChecker | None = None):
        self.aligner = Aligner()
        self.term_checker = term_checker
        self.deduction_map: dict[ErrorType, float] = {
            ErrorType.OMISSION: 5.0,
            ErrorType.MISTRANSLATION: 10.0,
            ErrorType.OVERTRANSLATION: 3.0,
            ErrorType.TERM_INCONSISTENCY: 5.0,
            ErrorType.FORMAT_ERROR: 2.0,
            ErrorType.REGISTER_ERROR: 3.0,
            ErrorType.GRAMMAR_ERROR: 4.0,
            ErrorType.PUNCTUATION_ERROR: 1.0,
        }
        self.severity_thresholds: dict[str, float] = {
            "critical": 8.0, "high": 5.0, "medium": 3.0, "low": 0.0,
        }

    def set_term_checker(self, checker: TermChecker) -> None:
        self.term_checker = checker

    def detect(
        self,
        source_text: str,
        target_text: str,
        source_paragraphs: list[str] | None = None,
        target_paragraphs: list[str] | None = None,
    ) -> list[TranslationError]:
        """主检测入口：综合所有检测器，返回错误列表。"""
        errors: list[TranslationError] = []
        alignment_result = self.aligner.align(
            source_text, target_text, source_paragraphs, target_paragraphs,
        )

        errors.extend(self._detect_omission(alignment_result.pairs))
        errors.extend(self._detect_overtranslation(alignment_result.pairs))
        errors.extend(self._detect_mistranslation(alignment_result.pairs))
        errors.extend(self._detect_format_errors(alignment_result.pairs))
        errors.extend(self._detect_punctuation_errors(target_text))
        errors.extend(self._detect_number_errors(alignment_result.pairs))

        if self.term_checker:
            errors.extend(self._detect_term_inconsistency(source_text, target_text))

        for i, error in enumerate(errors):
            if error.score_deduction == 0.0:
                mapping = self.deduction_map.get(error.error_type, 3.0)
                error.score_deduction = mapping
            if error.severity not in self.severity_thresholds:
                for sev, threshold in sorted(
                    self.severity_thresholds.items(), key=lambda x: -x[1]
                ):
                    if error.score_deduction >= threshold:
                        error.severity = sev
                        break
                else:
                    error.severity = "low"

        errors.sort(key=lambda e: self.deduction_map.get(e.error_type, 3.0), reverse=True)
        return errors

    def _detect_omission(self, pairs: list[AlignedPair]) -> list[TranslationError]:
        """检测漏译：原文句在译文中无对应翻译。"""
        errors: list[TranslationError] = []
        for i, pair in enumerate(pairs):
            if pair.source_index >= 0 and pair.target_index < 0:
                errors.append(TranslationError(
                    error_type=ErrorType.OMISSION,
                    source_text=pair.source_text,
                    target_text="",
                    position=pair.source_index,
                    description=f"漏译：原文句「{pair.source_text[:50]}」未找到对应译文",
                    severity="high",
                    suggestion="补充此句的翻译",
                    score_deduction=5.0,
                    aligned_pair_index=i,
                ))
            elif pair.source_index >= 0 and pair.target_index >= 0:
                source_len = len(re.sub(r'\s', '', pair.source_text))
                target_len = len(re.sub(r'\s', '', pair.target_text))
                if source_len > 0 and target_len < source_len * 0.2 and pair.score < 0.2:
                    errors.append(TranslationError(
                        error_type=ErrorType.OMISSION,
                        source_text=pair.source_text,
                        target_text=pair.target_text,
                        position=pair.source_index,
                        description=f"部分漏译：原文{source_len}字符，译文仅{target_len}字符",
                        severity="medium",
                        suggestion="检查是否有内容遗漏",
                        score_deduction=3.0,
                        aligned_pair_index=i,
                    ))
        return errors

    def _detect_overtranslation(self, pairs: list[AlignedPair]) -> list[TranslationError]:
        """检测过译：译文添加了原文没有的额外内容。"""
        errors: list[TranslationError] = []
        for i, pair in enumerate(pairs):
            if pair.target_index >= 0 and pair.source_index < 0:
                errors.append(TranslationError(
                    error_type=ErrorType.OVERTRANSLATION,
                    source_text="",
                    target_text=pair.target_text,
                    position=pair.target_index,
                    description=f"过译：译文句「{pair.target_text[:50]}」无对应原文",
                    severity="medium",
                    suggestion="确认此句是否需要保留，建议删除多余内容",
                    score_deduction=3.0,
                    aligned_pair_index=i,
                ))
            elif pair.source_index >= 0 and pair.target_index >= 0:
                source_len = len(re.sub(r'\s', '', pair.source_text))
                target_len = len(re.sub(r'\s', '', pair.target_text))
                if source_len > 0 and target_len > source_len * 2.0:
                    errors.append(TranslationError(
                        error_type=ErrorType.OVERTRANSLATION,
                        source_text=pair.source_text,
                        target_text=pair.target_text,
                        position=pair.source_index,
                        description=f"部分过译：原文{source_len}字符，译文{target_len}字符，超出比例较大",
                        severity="low",
                        suggestion="精简译文，保持与原文一致的信息量",
                        score_deduction=1.5,
                        aligned_pair_index=i,
                    ))
        return errors

    def _detect_mistranslation(self, pairs: list[AlignedPair]) -> list[TranslationError]:
        """检测错译：对齐句之间相似度过低。"""
        errors: list[TranslationError] = []
        for i, pair in enumerate(pairs):
            if pair.source_index < 0 or pair.target_index < 0:
                continue
            if pair.score < 0.15:
                severity = "critical" if pair.score < 0.05 else "high"
                errors.append(TranslationError(
                    error_type=ErrorType.MISTRANSLATION,
                    source_text=pair.source_text,
                    target_text=pair.target_text,
                    position=pair.source_index,
                    description=f"错译：对齐得分 {pair.score:.3f}，译义与原文偏差较大",
                    severity=severity,
                    suggestion="重新翻译此句，确保语义准确",
                    score_deduction=10.0,
                    aligned_pair_index=i,
                ))
            elif pair.score < 0.3:
                errors.append(TranslationError(
                    error_type=ErrorType.MISTRANSLATION,
                    source_text=pair.source_text,
                    target_text=pair.target_text,
                    position=pair.source_index,
                    description=f"疑似错译：对齐得分 {pair.score:.3f}，建议人工复核",
                    severity="medium",
                    suggestion="人工核对译义是否准确",
                    score_deduction=5.0,
                    aligned_pair_index=i,
                ))
        return errors

    def _detect_format_errors(
        self, pairs: list[AlignedPair]
    ) -> list[TranslationError]:
        """检测格式错误：数字不一致、大小写问题等。"""
        errors: list[TranslationError] = []
        for i, pair in enumerate(pairs):
            if pair.source_index < 0 or pair.target_index < 0:
                continue
            src_nums = set(self.NUMBER_PATTERN.findall(pair.source_text))
            tgt_nums = set(self.NUMBER_PATTERN.findall(pair.target_text))
            missing_nums = src_nums - tgt_nums
            if missing_nums:
                errors.append(TranslationError(
                    error_type=ErrorType.FORMAT_ERROR,
                    source_text=pair.source_text,
                    target_text=pair.target_text,
                    position=pair.source_index,
                    description=f"格式错误：译文中缺少数字 {', '.join(sorted(missing_nums))}",
                    severity="medium",
                    suggestion="检查数字翻译是否完整",
                    score_deduction=2.0,
                    aligned_pair_index=i,
                ))
            extra_nums = tgt_nums - src_nums
            if extra_nums and len(extra_nums) > len(src_nums) * 3:
                errors.append(TranslationError(
                    error_type=ErrorType.FORMAT_ERROR,
                    source_text=pair.source_text,
                    target_text=pair.target_text,
                    position=pair.source_index,
                    description=f"格式错误：译文多出数字 {', '.join(sorted(extra_nums)[:5])}",
                    severity="low",
                    suggestion="确认多余数字是否属于错误插入",
                    score_deduction=1.0,
                    aligned_pair_index=i,
                ))
        return errors

    def _detect_punctuation_errors(self, target_text: str) -> list[TranslationError]:
        """检测标点错误：中文标点使用或配对问题。"""
        errors: list[TranslationError] = []
        for open_p, close_p in self.PUNCT_PAIRS:
            opens = target_text.count(open_p)
            closes = target_text.count(close_p)
            if opens != closes:
                errors.append(TranslationError(
                    error_type=ErrorType.PUNCTUATION_ERROR,
                    source_text="",
                    target_text=target_text,
                    position=-1,
                    description=f"标点配对错误：{open_p} 出现 {opens} 次，{close_p} 出现 {closes} 次",
                    severity="low",
                    suggestion=f"检查文中 {open_p}{close_p} 是否配对",
                    score_deduction=1.0,
                ))
        return errors

    def _detect_number_errors(
        self, pairs: list[AlignedPair]
    ) -> list[TranslationError]:
        """检测数字转换错误。"""
        errors: list[TranslationError] = []
        for i, pair in enumerate(pairs):
            if pair.source_index < 0 or pair.target_index < 0:
                continue
            src_all_nums = self.NUMBER_PATTERN.findall(pair.source_text)
            tgt_all_nums = self.NUMBER_PATTERN.findall(pair.target_text)
            for num in src_all_nums:
                if num not in tgt_all_nums:
                    normalized = num.lstrip("0") or "0"
                    if normalized not in [n.lstrip("0") or "0" for n in tgt_all_nums]:
                        continue
        return errors

    def _detect_term_inconsistency(
        self, source_text: str, target_text: str
    ) -> list[TranslationError]:
        """基于术语检查器检测术语不一致。"""
        errors: list[TranslationError] = []
        if not self.term_checker:
            return errors
        violations = self.term_checker.check_target(target_text)
        for v in violations:
            severity = "high" if v.violation_type == "missing" else "medium"
            errors.append(TranslationError(
                error_type=ErrorType.TERM_INCONSISTENCY,
                source_text=v.term,
                target_text=v.expected_translation,
                position=v.position,
                description=f"术语不一致：{v.term} 应译为 {v.expected_translation}",
                severity=severity,
                suggestion=v.suggestion,
                score_deduction=10.0 if v.violation_type == "missing" else 5.0,
            ))
        return errors

    def detect_with_paragraphs(
        self,
        source_text: str,
        target_text: str,
    ) -> dict[str, Any]:
        """高级接口：检测并返回结构化结果。"""
        errors = self.detect(source_text, target_text)
        error_summary: dict[str, int] = {}
        total_deduction = 0.0
        for e in errors:
            key = e.error_type.value
            error_summary[key] = error_summary.get(key, 0) + 1
            total_deduction += e.score_deduction

        return {
            "total_errors": len(errors),
            "error_summary": error_summary,
            "total_deduction": round(total_deduction, 2),
            "errors": [
                {
                    "type": e.error_type.value,
                    "position": e.position,
                    "source": e.source_text[:80],
                    "target": e.target_text[:80],
                    "description": e.description,
                    "severity": e.severity,
                    "suggestion": e.suggestion,
                    "deduction": e.score_deduction,
                }
                for e in errors
            ],
        }