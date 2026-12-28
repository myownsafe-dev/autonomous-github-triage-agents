from __future__ import annotations

import math
import re
from collections import Counter

_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def find_similar_issues(
    query_title: str,
    query_body: str,
    existing_issues: list[dict],
    top_k: int = 3,
    min_score: float = 0.25,
) -> list[dict]:
    """
    Rank existing open issues by TF-IDF cosine similarity.
    Runs locally with zero external dependencies.
    """
    if not existing_issues:
        return []

    query_tokens = _tokenize(f"{query_title} {query_body}")
    if not query_tokens:
        return []

    docs = []
    df: Counter[str] = Counter()
    for issue in existing_issues:
        tokens = _tokenize(f"{issue.get('title', '')} {issue.get('body', '')}")
        docs.append((issue, Counter(tokens)))
        for term in set(tokens):
            df[term] += 1

    n_docs = len(docs)
    query_tf = Counter(query_tokens)

    def tfidf_vec(tf: Counter[str]) -> dict[str, float]:
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((n_docs + 1) / (df.get(term, 0) + 1)) + 1.0
            vec[term] = count * idf
        return vec

    q_vec = tfidf_vec(query_tf)
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scored: list[dict] = []
    for issue, tf in docs:
        d_vec = tfidf_vec(tf)
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
        dot = sum(q_vec[t] * d_vec.get(t, 0.0) for t in q_vec)
        score = dot / (q_norm * d_norm)
        if score >= min_score:
            scored.append(
                {
                    "number": issue.get("number"),
                    "title": issue.get("title", ""),
                    "score": round(score, 3),
                }
            )

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]
