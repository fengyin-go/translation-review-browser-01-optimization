"""多语种配置与校验规则引擎。

支持的语种配置：
- 中英（zh-en）：中文简体 -> 英文
- 英中（en-zh）：英文 -> 中文简体
- 中英 UK（zh-en_uk）：中文简体 -> 英式英文
- 中日（zh-ja）：中文 -> 日文
- 中韩（zh-ko）：中文 -> 韩文

每个语种对有其独特的校验规则：
- 字符集校验
- 长度比例期望
- 标点规则
- 数字格式
- 特殊禁忌词
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ScriptType(str, Enum):
    CJK = "cjk"
    LATIN = "latin"
    KANA = "kana"
    HANGUL = "hangul"
    ARABIC = "arabic"
    MIXED = "mixed"


@dataclass
class LangProfile:
    """语种配置文件。"""
    lang_code: str
    lang_name: str
    script_type: ScriptType
    direction: str  # ltr or rtl
    character_range: list[tuple[int, int]]
    common_punctuation: str
    quote_pairs: list[tuple[str, str]]
    word_separator: str = " "
    sentence_endings: str = ".!?。！？"
    length_ratio_range: tuple[float, float] = (0.5, 1.8)
    forbidden_patterns: list[str] = field(default_factory=list)
    required_charsets: list[str] = field(default_factory=list)


class LangConfig:
    """语种配置管理。

    内置常用语种配对的完整规则。
    """

    PROFILES: dict[str, LangProfile] = {
        "zh-CN": LangProfile(
            lang_code="zh-CN", lang_name="中文简体",
            script_type=ScriptType.CJK, direction="ltr",
            character_range=[(0x4E00, 0x9FFF), (0x3400, 0x4DBF)],
            common_punctuation="，。！？；：""''（）【】《》—…",
            quote_pairs=[(""", """), ("'", "'"), ("（", "）"), ("《", "》")],
            word_separator="",
            sentence_endings="。！？",
            length_ratio_range=(0.6, 1.5),
        ),
        "en-US": LangProfile(
            lang_code="en-US", lang_name="English (US)",
            script_type=ScriptType.LATIN, direction="ltr",
            character_range=[(0x0020, 0x007E), (0x00A0, 0x00FF)],
            common_punctuation=",.!?;:'\"()-—…",
            quote_pairs=[('"', '"'), ("'", "'"), ("(", ")")],
            word_separator=" ",
            sentence_endings=".!?",
            length_ratio_range=(0.5, 1.8),
        ),
        "en-UK": LangProfile(
            lang_code="en-UK", lang_name="English (UK)",
            script_type=ScriptType.LATIN, direction="ltr",
            character_range=[(0x0020, 0x007E), (0x00A0, 0x00FF)],
            common_punctuation=",.!?;:'\"()-—…",
            quote_pairs=[('"', '"'), ("'", "'"), ("(", ")")],
            word_separator=" ",
            sentence_endings=".!?",
            length_ratio_range=(0.5, 1.8),
            forbidden_patterns=[r'\bcolor\b', r'\bfavor\b', r'\bcenter\b',
                              r'\bgray\b', r'\btheater\b', r'\btraveler\b'],
            required_charsets=["colour", "favour", "centre", "grey", "theatre", "traveller"],
        ),
        "ja-JP": LangProfile(
            lang_code="ja-JP", lang_name="日本語",
            script_type=ScriptType.KANA, direction="ltr",
            character_range=[(0x3040, 0x309F), (0x30A0, 0x30FF),
                           (0x4E00, 0x9FFF)],
            common_punctuation="、。！？；：「」『』（）【】…",
            quote_pairs=[("「", "」"), ("『", "』"), ("（", "）")],
            word_separator="",
            sentence_endings="。！？",
            length_ratio_range=(0.5, 1.6),
        ),
        "ko-KR": LangProfile(
            lang_code="ko-KR", lang_name="한국어",
            script_type=ScriptType.HANGUL, direction="ltr",
            character_range=[(0xAC00, 0xD7AF), (0x1100, 0x11FF),
                           (0x3130, 0x318F)],
            common_punctuation=",.!?;:'\"()《》—…",
            quote_pairs=[('"', '"'), ("'", "'"), ("(", ")"), ("《", "》")],
            word_separator=" ",
            sentence_endings=".!?",
            length_ratio_range=(0.5, 1.6),
        ),
    }

    LANGUAGE_PAIRS: dict[str, dict[str, Any]] = {
        "zh-en": {
            "name": "中译英",
            "source": "zh-CN",
            "target": "en-US",
            "description": "中文简体 -> 英文（美式）",
            "review_mode": "three_tier",
        },
        "en-zh": {
            "name": "英译中",
            "source": "en-US",
            "target": "zh-CN",
            "description": "英文 -> 中文简体",
            "review_mode": "three_tier",
        },
        "zh-en_uk": {
            "name": "中译英（英式）",
            "source": "zh-CN",
            "target": "en-UK",
            "description": "中文简体 -> 英式英文",
            "review_mode": "three_tier",
        },
        "zh-ja": {
            "name": "中译日",
            "source": "zh-CN",
            "target": "ja-JP",
            "description": "中文简体 -> 日文",
            "review_mode": "two_tier",
        },
        "zh-ko": {
            "name": "中译韩",
            "source": "zh-CN",
            "target": "ko-KR",
            "description": "中文简体 -> 韩文",
            "review_mode": "two_tier",
        },
        "en-ja": {
            "name": "英译日",
            "source": "en-US",
            "target": "ja-JP",
            "description": "英文 -> 日文",
            "review_mode": "two_tier",
        },
    }

    def get_profile(self, lang_code: str) -> LangProfile | None:
        """获取语种配置文件。"""
        return self.PROFILES.get(lang_code)

    def get_pair_config(self, pair_code: str) -> dict[str, Any] | None:
        """获取语种对配置。"""
        return self.LANGUAGE_PAIRS.get(pair_code)

    def list_pairs(self) -> list[dict[str, Any]]:
        """列出所有支持的语种对。"""
        return [
            {"code": code, **config}
            for code, config in self.LANGUAGE_PAIRS.items()
        ]

    def list_profiles(self) -> list[dict[str, Any]]:
        """列出所有语种配置文件。"""
        return [
            {"code": p.lang_code, "name": p.lang_name,
             "script": p.script_type.value, "direction": p.direction}
            for p in self.PROFILES.values()
        ]


class LangValidator:
    """语种校验器：基于语种配置对译文进行规则校验。

    支持：
    - 字符集合规检查
    - 长度比例检查
    - 标点符号规范检查
    - 禁忌词检测
    """

    def __init__(self, lang_config: LangConfig | None = None):
        self.lang_config = lang_config or LangConfig()

    def validate_characters(self, text: str, profile: LangProfile) -> dict[str, Any]:
        """检查文本字符是否符合语种要求。"""
        suspicious_chars: list[dict[str, Any]] = []
        total = len(text)
        in_range = 0
        for i, ch in enumerate(text):
            if ch.isspace() or ch in profile.common_punctuation:
                continue
            code = ord(ch)
            if any(low <= code <= high for low, high in profile.character_range):
                in_range += 1
            else:
                suspicious_chars.append({
                    "position": i, "char": ch, "code": f"U+{code:04X}",
                })

        ratio = in_range / max(total, 1)
        compliant = ratio >= 0.95

        return {
            "compliant": compliant,
            "total_chars": total,
            "in_range_chars": in_range,
            "compliance_ratio": round(ratio, 4),
            "suspicious": suspicious_chars[:20],
            "suspicious_count": len(suspicious_chars),
        }

    def validate_length_ratio(
        self, source_text: str, target_text: str, pair_code: str
    ) -> dict[str, Any]:
        """检查原文与译文的长度比例是否在期望范围内。"""
        pair_config = self.lang_config.get_pair_config(pair_code)
        if not pair_config:
            return {"valid": True, "message": "未找到语种对配置，跳过长度检查"}

        target_profile = self.lang_config.get_profile(pair_config["target"])
        if not target_profile:
            return {"valid": True, "message": "未找到目标语种配置，跳过长度检查"}

        source_len = len(source_text.strip())
        target_len = len(target_text.strip())
        if source_len == 0:
            return {"valid": True, "ratio": 0, "message": "原文为空"}

        ratio = target_len / source_len
        low, high = target_profile.length_ratio_range
        valid = low <= ratio <= high

        return {
            "valid": valid,
            "ratio": round(ratio, 4),
            "expected_range": [low, high],
            "source_length": source_len,
            "target_length": target_len,
            "message": (
                f"长度比例 {ratio:.2f}，期望范围 [{low:.1f}, {high:.1f}]"
                + ("，合格" if valid else "，不符合期望")
            ),
        }

    def validate_punctuation(self, text: str, profile: LangProfile) -> dict[str, Any]:
        """检查标点使用是否规范。"""
        issues: list[dict[str, Any]] = []
        for open_p, close_p in profile.quote_pairs:
            opens = text.count(open_p)
            closes = text.count(close_p)
            if opens != closes:
                issues.append({
                    "type": "unbalanced_quotes",
                    "open": open_p, "close": close_p,
                    "open_count": opens, "close_count": closes,
                    "message": f"标点 {open_p}{close_p} 不配对：{opens} vs {closes}",
                })

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "issue_count": len(issues),
        }

    def validate_forbidden_patterns(
        self, text: str, profile: LangProfile
    ) -> dict[str, Any]:
        """检查文本是否包含禁忌模式。"""
        matches: list[dict[str, Any]] = []
        for pattern in profile.forbidden_patterns:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                matches.append({
                    "pattern": pattern,
                    "word": match.group(),
                    "position": match.start(),
                })

        return {
            "valid": len(matches) == 0,
            "matches": matches,
            "match_count": len(matches),
        }

    def full_validation(
        self, source_text: str, target_text: str, pair_code: str
    ) -> dict[str, Any]:
        """执行完整的语种校验。"""
        pair_config = self.lang_config.get_pair_config(pair_code)
        if not pair_config:
            return {"valid": False, "message": f"不支持的语种对：{pair_code}"}

        source_profile = self.lang_config.get_profile(pair_config["source"])
        target_profile = self.lang_config.get_profile(pair_config["target"])
        if not source_profile or not target_profile:
            return {"valid": False, "message": "语种配置文件缺失"}

        char_check = self.validate_characters(target_text, target_profile)
        length_check = self.validate_length_ratio(source_text, target_text, pair_code)
        punct_check = self.validate_punctuation(target_text, target_profile)
        forbidden_check = self.validate_forbidden_patterns(target_text, target_profile)

        overall_valid = all([
            char_check["compliant"],
            length_check["valid"],
            punct_check["valid"],
            forbidden_check["valid"],
        ])

        return {
            "valid": overall_valid,
            "pair_code": pair_code,
            "pair_name": pair_config["name"],
            "source_lang": source_profile.lang_name,
            "target_lang": target_profile.lang_name,
            "character_check": char_check,
            "length_check": length_check,
            "punctuation_check": punct_check,
            "forbidden_check": forbidden_check,
            "issues_found": sum([
                char_check["suspicious_count"],
                0 if length_check["valid"] else 1,
                punct_check["issue_count"],
                forbidden_check["match_count"],
            ]),
        }