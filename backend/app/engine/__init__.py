"""AI 翻译质量核验引擎：句对齐、术语检查、错误检测、评分和状态机。"""

from app.engine.alignment import Aligner, AlignmentResult, AlignedPair
from app.engine.terminology import TermChecker, TermMatch, TermViolation
from app.engine.error_detector import ErrorDetector, TranslationError, ErrorType
from app.engine.scoring import QualityScorer, ScoreResult, ScoreDetail
from app.engine.state_machine import ReviewStateMachine, ReviewState, ReviewEvent
from app.engine.lang_validator import LangValidator, LangProfile, LangConfig

__all__ = [
    "Aligner",
    "AlignmentResult",
    "AlignedPair",
    "TermChecker",
    "TermMatch",
    "TermViolation",
    "ErrorDetector",
    "TranslationError",
    "ErrorType",
    "QualityScorer",
    "ScoreResult",
    "ScoreDetail",
    "ReviewStateMachine",
    "ReviewState",
    "ReviewEvent",
    "LangValidator",
    "LangProfile",
    "LangConfig",
]