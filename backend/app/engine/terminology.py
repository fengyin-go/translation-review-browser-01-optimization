"""术语一致性检查引擎：基于 Trie 树的多模式匹配，支持中英术语字典。

核心功能：
- 多模式高效匹配（Aho-Corasick 风格 Trie）
- 术语缺失检测：术语字典中存在但译文中未找到
- 术语不一致检测：译文中使用了非标准术语
- 模糊匹配：允许词形变化
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TermMatch:
    """术语匹配结果。"""
    term: str
    translation: str
    position: int
    length: int
    source_text: str
    target_context: str
    matched_in_target: bool = False
    match_score: float = 1.0


@dataclass
class TermViolation:
    """术语违规项。"""
    term: str
    expected_translation: str
    actual_text: str | None
    violation_type: str  # missing, inconsistent, spelling
    position: int = -1
    severity: str = "medium"
    suggestion: str = ""


class TrieNode:
    """Trie 树节点，用于高效多模式匹配。"""
    __slots__ = ("children", "output", "fail")

    def __init__(self):
        self.children: dict[str, TrieNode] = {}
        self.output: list[str] = []
        self.fail: TrieNode | None = None


class TermChecker:
    """术语一致性检查器。

    基于 Trie + 失败链的多模式匹配引擎，支持：
    - 精确匹配：检测译文是否包含标准译法
    - 模糊匹配：允许词形小变化（单复数、时态等）
    - 缺失检测：术语在译文中未出现
    """

    FUZZY_SUFFIXES = {"s", "es", "ed", "ing", "ly", "er", "est", "tion", "sion", "ment", "ness"}
    FUZZY_PREFIXES = {"re", "un", "in", "dis", "pre", "over", "under"}

    def __init__(self):
        self.term_dict: dict[str, str] = {}
        self._root = TrieNode()
        self._built = False

    def add_term(self, source_term: str, target_translation: str) -> None:
        """添加术语对到字典。"""
        key = source_term.lower().strip()
        self.term_dict[key] = target_translation.strip()
        self._built = False

    def load_terms(self, terms: list[dict[str, str]]) -> None:
        """批量加载术语对，每项含 source 和 target 字段。"""
        for item in terms:
            source = item.get("source", item.get("term", ""))
            target = item.get("target", item.get("translation", ""))
            if source and target:
                self.add_term(source, target)
        self._build_trie()

    def _build_trie(self) -> None:
        """构建 Trie 树和失败链接。"""
        self._root = TrieNode()
        for term, translation in self.term_dict.items():
            node = self._root
            tokens = self._tokenize(term)
            for token in tokens:
                if token not in node.children:
                    node.children[token] = TrieNode()
                node = node.children[token]
            node.output.append(term)

        queue: deque[TrieNode] = deque()
        for child in self._root.children.values():
            child.fail = self._root
            queue.append(child)

        while queue:
            current = queue.popleft()
            for char, child in current.children.items():
                queue.append(child)
                fail_node = current.fail
                while fail_node is not None and char not in fail_node.children:
                    fail_node = fail_node.fail
                child.fail = fail_node.children.get(char, self._root) if fail_node else self._root
                child.output.extend(child.fail.output if child.fail else [])

        self._built = True

    def _tokenize(self, text: str) -> list[str]:
        """分词：中文按字符，英文按单词。"""
        tokens: list[str] = []
        pattern = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z]+|\d+")
        for match in pattern.finditer(text.lower()):
            chunk = match.group()
            if re.match(r"[\u4e00-\u9fff]", chunk):
                tokens.extend(list(chunk))
            else:
                tokens.append(chunk)
        return tokens

    def _fuzzy_match(self, word: str, candidates: list[str]) -> float:
        """模糊匹配：计算与候选词的最优相似度。"""
        best = 0.0
        for cand in candidates:
            if word == cand:
                return 1.0
            if abs(len(word) - len(cand)) <= 2:
                if len(word) > 3 and (word.startswith(cand[:3]) or cand.startswith(word[:3])):
                    best = max(best, 0.85)
                edit_sim = self._edit_similarity(word, cand)
                best = max(best, edit_sim)
        return best

    def _edit_similarity(self, a: str, b: str) -> float:
        """编辑距离相似度。"""
        if not a or not b:
            return 0.0
        m, n = len(a), len(b)
        dp = [[0] * (n + 1) for _ in range(m + 1)]
        for i in range(m + 1):
            dp[i][0] = i
        for j in range(n + 1):
            dp[0][j] = j
        for i in range(1, m + 1):
            for j in range(1, n + 1):
                cost = 0 if a[i - 1] == b[j - 1] else 1
                dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
        return 1.0 - dp[m][n] / max(m, n)

    def search_source_terms(self, source_text: str) -> list[TermMatch]:
        """在原文中搜索包含的术语。"""
        if not self._built:
            self._build_trie()
        tokens = self._tokenize(source_text)
        results: list[TermMatch] = []
        node = self._root
        for pos, token in enumerate(tokens):
            while node is not self._root and token not in node.children:
                node = node.fail or self._root
            node = node.children.get(token, self._root)
            for term in node.output:
                if term in self.term_dict:
                    context_start = max(0, pos - 3)
                    context_end = min(len(tokens), pos + 4)
                    context = "".join(tokens[context_start:context_end]) if any(
                        re.match(r"[\u4e00-\u9fff]", t) for t in tokens
                    ) else " ".join(tokens[context_start:context_end])
                    results.append(TermMatch(
                        term=term,
                        translation=self.term_dict[term],
                        position=pos,
                        length=len(term),
                        source_text=source_text,
                        target_context=context,
                    ))
        return results

    def check_target(
        self, target_text: str, source_terms: list[str] | None = None
    ) -> list[TermViolation]:
        """检查译文中是否存在术语不一致。

        Args:
            target_text: 译文字符串
            source_terms: 需要检查的原文术语列表，不提供则检查全部

        Returns:
            术语违规项列表
        """
        if not self._built:
            self._build_trie()
        violations: list[TermViolation] = []
        target_lower = target_text.lower()
        terms_to_check = source_terms if source_terms else list(self.term_dict.keys())

        for term in terms_to_check:
            if term not in self.term_dict:
                continue
            expected = self.term_dict[term].lower()
            found = expected in target_lower

            if not found:
                fuzzy_score = self._fuzzy_match(expected, target_lower.split())
                if fuzzy_score >= 0.7:
                    violations.append(TermViolation(
                        term=term, expected_translation=self.term_dict[term],
                        actual_text=None, violation_type="spelling",
                        severity="low",
                        suggestion=f"术语「{term}」的译法「{self.term_dict[term]}」拼写需确认",
                    ))
                else:
                    violations.append(TermViolation(
                        term=term, expected_translation=self.term_dict[term],
                        actual_text=None, violation_type="missing",
                        severity="high",
                        suggestion=f"术语「{term}」未在译文中找到，建议使用「{self.term_dict[term]}」",
                    ))

        return violations

    def full_check(
        self, source_text: str, target_text: str
    ) -> dict[str, Any]:
        """完整术语一致性检查：先提取原文术语，再检查译文匹配。"""
        terms_found = self.search_source_terms(source_text)
        source_terms = [t.term for t in terms_found]
        violations = self.check_target(target_text, source_terms)

        return {
            "total_terms": len(self.term_dict),
            "terms_in_source": len(terms_found),
            "found_terms": [
                {"term": t.term, "translation": t.translation, "position": t.position}
                for t in terms_found
            ],
            "violations_count": len(violations),
            "violations": [
                {
                    "term": v.term,
                    "expected": v.expected_translation,
                    "violation_type": v.violation_type,
                    "severity": v.severity,
                    "suggestion": v.suggestion,
                }
                for v in violations
            ],
            "compliance_rate": (
                (len(terms_found) - len(violations)) / len(terms_found) * 100
                if terms_found else 100.0
            ),
        }