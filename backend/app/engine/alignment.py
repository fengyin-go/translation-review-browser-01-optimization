"""原文-译文句对齐引擎：基于动态规划（Needleman-Wunsch）的中英句子对齐算法。

支持词粒度/字符粒度对齐，可配置匹配分数和惩罚参数。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AlignedPair:
    """一个对齐对：原文句 -> 译文句（可能为空表示缺失）。"""
    source_index: int
    target_index: int
    source_text: str
    target_text: str
    score: float
    source_tokens: list[str] = field(default_factory=list)
    target_tokens: list[str] = field(default_factory=list)


@dataclass
class AlignmentResult:
    """全文对齐结果。"""
    pairs: list[AlignedPair]
    source_sentences: list[str]
    target_sentences: list[str]
    total_score: float
    unmatched_source: list[int]
    unmatched_target: list[int]
    alignment_matrix: list[list[float]] = field(default_factory=list)


class Aligner:
    """句子对齐器，基于动态规划的全局序列对齐算法。

    使用 Needleman-Wunsch 框架，支持三种编辑操作：
    - 匹配/替换：原文句与译文句对应
    - 插入：译文多出句子（可能为漏译）
    - 删除：原文被跳过（可能为过译）
    """

    MATCH = 2.0
    MISMATCH = -1.0
    GAP = -1.0
    SIMILARITY_THRESHOLD = 0.3

    def __init__(
        self,
        match: float = 2.0,
        mismatch: float = -1.0,
        gap_penalty: float = -1.0,
        similarity_threshold: float = 0.3,
    ):
        self.match = match
        self.mismatch = mismatch
        self.gap = gap_penalty
        self.similarity_threshold = similarity_threshold

    def _tokenize(self, text: str) -> list[str]:
        """对文本进行分词：中文按字符，英文按单词。"""
        tokens: list[str] = []
        pattern = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z]+|\d+|[^\s]")
        for match in pattern.finditer(text):
            chunk = match.group()
            if re.match(r"[\u4e00-\u9fff]", chunk):
                tokens.extend(list(chunk))
            else:
                tokens.append(chunk.lower())
        return tokens

    def _cosine_similarity(self, tokens_a: list[str], tokens_b: list[str]) -> float:
        """计算两个 token 集合的余弦相似度。"""
        if not tokens_a or not tokens_b:
            return 0.0
        freq_a: dict[str, int] = {}
        freq_b: dict[str, int] = {}
        for t in tokens_a:
            freq_a[t] = freq_a.get(t, 0) + 1
        for t in tokens_b:
            freq_b[t] = freq_b.get(t, 0) + 1

        dot = sum(freq_a[t] * freq_b.get(t, 0) for t in freq_a)
        norm_a = sum(v * v for v in freq_a.values()) ** 0.5
        norm_b = sum(v * v for v in freq_b.values()) ** 0.5
        return dot / (norm_a * norm_b) if norm_a > 0 and norm_b > 0 else 0.0

    def _sentence_similarity(self, source: str, target: str) -> float:
        """计算两个句子的相似度。"""
        tokens_s = self._tokenize(source)
        tokens_t = self._tokenize(target)
        return self._cosine_similarity(tokens_s, tokens_t)

    def _split_sentences(self, text: str) -> list[str]:
        """将段落分割为句子。"""
        sep_pattern = re.compile(r'(?<=[.?!。！？\n])\s*')
        spans = list(sep_pattern.split(text))
        sentences = [s.strip() for s in spans if s.strip()]
        return sentences if sentences else [text.strip()] if text.strip() else []

    def align(
        self,
        source_text: str,
        target_text: str,
        source_paragraphs: list[str] | None = None,
        target_paragraphs: list[str] | None = None,
    ) -> AlignmentResult:
        """执行全文句子对齐。

        Args:
            source_text: 原文全文
            target_text: 译文全文
            source_paragraphs: 已分段的原文（可选）
            target_paragraphs: 已分段的译文（可选）

        Returns:
            AlignmentResult 包含对齐对、未匹配句子和评分矩阵
        """
        if source_paragraphs:
            source_sents = source_paragraphs
        else:
            source_sents = self._split_sentences(source_text)
        if target_paragraphs:
            target_sents = target_paragraphs
        else:
            target_sents = self._split_sentences(target_text)

        n, m = len(source_sents), len(target_sents)
        if n == 0 and m == 0:
            return AlignmentResult(
                pairs=[], source_sentences=source_sents,
                target_sentences=target_sents, total_score=0.0,
                unmatched_source=[], unmatched_target=[],
            )

        matrix = [[0.0] * (m + 1) for _ in range(n + 1)]
        for i in range(1, n + 1):
            matrix[i][0] = matrix[i - 1][0] + self.gap
        for j in range(1, m + 1):
            matrix[0][j] = matrix[0][j - 1] + self.gap

        trace = [[0] * (m + 1) for _ in range(n + 1)]

        for i in range(1, n + 1):
            for j in range(1, m + 1):
                sim = self._sentence_similarity(source_sents[i - 1], target_sents[j - 1])
                diag = matrix[i - 1][j - 1] + (self.match if sim >= self.similarity_threshold else self.mismatch)
                up = matrix[i - 1][j] + self.gap
                left = matrix[i][j - 1] + self.gap

                if diag >= up and diag >= left:
                    matrix[i][j] = diag
                    trace[i][j] = 0
                elif up >= left:
                    matrix[i][j] = up
                    trace[i][j] = 1
                else:
                    matrix[i][j] = left
                    trace[i][j] = -1

        pairs: list[AlignedPair] = []
        i, j = n, m
        while i > 0 or j > 0:
            if i > 0 and j > 0 and trace[i][j] == 0:
                sim = self._sentence_similarity(source_sents[i - 1], target_sents[j - 1])
                pairs.append(AlignedPair(
                    source_index=i - 1, target_index=j - 1,
                    source_text=source_sents[i - 1], target_text=target_sents[j - 1],
                    score=round(sim, 4),
                    source_tokens=self._tokenize(source_sents[i - 1]),
                    target_tokens=self._tokenize(target_sents[j - 1]),
                ))
                i -= 1
                j -= 1
            elif i > 0 and (j == 0 or trace[i][j] == 1):
                pairs.append(AlignedPair(
                    source_index=i - 1, target_index=-1,
                    source_text=source_sents[i - 1], target_text="",
                    score=self.gap,
                    source_tokens=self._tokenize(source_sents[i - 1]),
                ))
                i -= 1
            else:
                pairs.append(AlignedPair(
                    source_index=-1, target_index=j - 1,
                    source_text="", target_text=target_sents[j - 1],
                    score=self.gap,
                    target_tokens=self._tokenize(target_sents[j - 1]),
                ))
                j -= 1

        pairs.reverse()
        unmatched_source = [
            idx for idx in range(n)
            if not any(p.source_index == idx and p.target_index >= 0 for p in pairs)
        ]
        unmatched_target = [
            idx for idx in range(m)
            if not any(p.target_index == idx and p.source_index >= 0 for p in pairs)
        ]
        max_score = max(n, m) * self.match
        normalized = matrix[n][m] / max_score if max_score > 0 else 0.0

        return AlignmentResult(
            pairs=pairs,
            source_sentences=source_sents,
            target_sentences=target_sents,
            total_score=round(normalized, 4),
            unmatched_source=unmatched_source,
            unmatched_target=unmatched_target,
            alignment_matrix=matrix,
        )

    def segment_and_align(
        self,
        document: dict[str, str],
    ) -> dict[str, Any]:
        """高级接口：接受文档字典，执行段落级分割和句子对齐。"""
        source = document.get("source", document.get("source_text", ""))
        target = document.get("target", document.get("target_text", ""))
        source_paras = document.get("source_paragraphs")
        target_paras = document.get("target_paragraphs")

        result = self.align(source, target, source_paras, target_paras)

        alignment_details = []
        for pair in result.pairs:
            status = "aligned"
            if pair.source_index < 0:
                status = "extra_target"
            elif pair.target_index < 0:
                status = "missing_target"
            alignment_details.append({
                "source_index": pair.source_index,
                "target_index": pair.target_index,
                "source_text": pair.source_text,
                "target_text": pair.target_text,
                "score": pair.score,
                "status": status,
            })

        return {
            "pairs": alignment_details,
            "total_score": result.total_score,
            "source_count": len(result.source_sentences),
            "target_count": len(result.target_sentences),
            "matched_count": sum(
                1 for p in result.pairs if p.source_index >= 0 and p.target_index >= 0
            ),
            "unmatched_source": result.unmatched_source,
            "unmatched_target": result.unmatched_target,
        }