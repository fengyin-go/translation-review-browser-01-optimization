"""翻译质量快速分析：基于 TF-IDF 的句子相似度比对与质量预判。

支持：
- 快速文本相似度计算
- 批量翻译质量预筛
- 相似度阈值触发人工审校建议
- 分析历史记录
"""

from __future__ import annotations

import re
from collections import Counter
from contextlib import closing
from math import log, sqrt
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/triage", tags=["质量预判"])

# 翻译质量等级标签
QUALITY_LABELS = {
    "excellent": "优秀",
    "good": "良好",
    "fair": "合格",
    "poor": "待改进",
    "unacceptable": "不合格",
}


def tokens(text: str) -> Counter:
    """对文本进行分词：中文按 2-gram，英文按单词。"""
    chunks = re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", text.lower())
    result: Counter = Counter()
    for chunk in chunks:
        if chunk.isascii() or len(chunk) == 1:
            result[chunk] += 1
        else:
            for i in range(len(chunk) - 1):
                result[chunk[i:i + 2]] += 1
    return result


def tfidf_vector(counts: Counter, doc_count: int, frequency: Counter) -> dict[str, float]:
    """计算 TF-IDF 向量。"""
    return {
        t: (1 + log(n)) * (1 + log((1 + doc_count) / (1 + frequency[t])))
        for t, n in counts.items()
    }


def cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    """计算两个向量的余弦相似度。"""
    dot = sum(v * vec_b.get(t, 0) for t, v in vec_a.items())
    norm_a = sqrt(sum(v * v for v in vec_a.values()))
    norm_b = sqrt(sum(v * v for v in vec_b.values()))
    return dot / (norm_a * norm_b) if norm_a > 0 and norm_b > 0 else 0.0


def quality_from_similarity(sim: float) -> dict[str, str | float]:
    """将相似度映射为质量等级。"""
    if sim >= 0.85:
        return {"label": "excellent", "label_cn": QUALITY_LABELS["excellent"], "score": round(sim * 100, 1)}
    elif sim >= 0.70:
        return {"label": "good", "label_cn": QUALITY_LABELS["good"], "score": round(sim * 100, 1)}
    elif sim >= 0.55:
        return {"label": "fair", "label_cn": QUALITY_LABELS["fair"], "score": round(sim * 100, 1)}
    elif sim >= 0.40:
        return {"label": "poor", "label_cn": QUALITY_LABELS["poor"], "score": round(sim * 100, 1)}
    else:
        return {"label": "unacceptable", "label_cn": QUALITY_LABELS["unacceptable"], "score": round(sim * 100, 1)}


class TriageInput(BaseModel):
    source: str = Field(min_length=1, max_length=8192, description="原文文本")
    target: str = Field(min_length=1, max_length=8192, description="译文文本")
    lang_pair: str = Field(default="zh-en", description="语种对")


class TriageResult(BaseModel):
    similarity: float
    quality: dict[str, str | float]
    source_length: int
    target_length: int
    length_ratio: float
    suggestion: str


class BatchInput(BaseModel):
    pairs: list[dict[str, str]] = Field(min_length=1, max_length=200, description="原文-译文对列表 [{'source':'...','target':'...'}]")
    lang_pair: str = Field(default="zh-en")


@router.post("/predict", response_model=TriageResult)
def predict_quality(item: TriageInput) -> TriageResult:
    """对单个原文-译文对进行质量预判。

    使用 TF-IDF 向量化后计算余弦相似度，相似度越高表示翻译质量可能越好。
    此方法为轻量级预判，用于快速筛选需要人工审校的文档。
    """
    source_text = item.source.strip()
    target_text = item.target.strip()

    if len(source_text) < 2:
        raise HTTPException(422, "原文至少需要 2 个字符")
    if len(target_text) < 2:
        raise HTTPException(422, "译文至少需要 2 个字符")

    src_tokens = tokens(source_text)
    tgt_tokens = tokens(target_text)
    all_docs = [src_tokens, tgt_tokens]
    doc_count = len(all_docs)
    frequency = Counter()
    for doc in all_docs:
        frequency.update(doc)

    src_vec = tfidf_vector(src_tokens, doc_count, frequency)
    tgt_vec = tfidf_vector(tgt_tokens, doc_count, frequency)
    sim = cosine_similarity(src_vec, tgt_vec)
    quality = quality_from_similarity(sim)

    src_len = len(source_text)
    tgt_len = len(target_text)
    ratio = round(tgt_len / max(src_len, 1), 2)

    if sim < 0.40:
        suggestion = "翻译质量严重不足，建议重译或深度审校"
    elif sim < 0.55:
        suggestion = "翻译质量偏低，建议人工全面审校"
    elif sim < 0.70:
        suggestion = "翻译质量一般，建议重点审校关键段落"
    elif sim < 0.85:
        suggestion = "翻译质量良好，建议抽查审校"
    else:
        suggestion = "翻译质量优秀，可进入最终审核流程"

    return TriageResult(
        similarity=round(sim, 4),
        quality=quality,
        source_length=src_len,
        target_length=tgt_len,
        length_ratio=ratio,
        suggestion=suggestion,
    )


@router.post("/batch")
def batch_predict(item: BatchInput) -> list[TriageResult]:
    """批量对多个原文-译文对进行质量预判。"""
    results: list[TriageResult] = []
    for pair in item.pairs:
        source = pair.get("source", "")
        target = pair.get("target", "")
        if len(source) < 2 or len(target) < 2:
            results.append(TriageResult(
                similarity=0.0,
                quality={"label": "unacceptable", "label_cn": "不合格", "score": 0.0},
                source_length=len(source),
                target_length=len(target),
                length_ratio=0.0,
                suggestion="文本长度不足，无法分析",
            ))
            continue
        try:
            result = predict_quality(TriageInput(
                source=source, target=target, lang_pair=item.lang_pair,
            ))
            results.append(result)
        except Exception:
            results.append(TriageResult(
                similarity=0.0,
                quality={"label": "error", "label_cn": "分析失败", "score": 0.0},
                source_length=len(source),
                target_length=len(target),
                length_ratio=0.0,
                suggestion="分析过程中出现错误",
            ))
    return results