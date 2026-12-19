"""Two separate BM25 indexes (PLAN.md section 2): policy clauses, and prior case notes.

Policy is chunked by clause boundary (one RULE-ID block = one chunk), so a clause is never retrieved
without its own condition and action. Case notes are filtered to the alert's merchant category before
ranking, which prevents a precedent from an unrelated category being cited.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache

from rank_bm25 import BM25Okapi

from config import CASE_NOTES_PATH, POLICY_PATH, RETRIEVAL_MIN_SCORE, RETRIEVAL_TOP_K

_STOP = {"a", "an", "and", "the", "of", "on", "or", "to", "in", "for", "with", "by", "is", "at", "from", "than", "if", "any", "no"}
_HEADER = re.compile(r"^## (RULE-[A-Z0-9-]+) \| action: (approve|decline|escalate)\s*$", re.M)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower()) if t not in _STOP]


@dataclass(frozen=True)
class Clause:
    clause_id: str
    action: str
    text: str  # condition and action together, one chunk


def parse_policy(markdown: str) -> list[Clause]:
    matches = list(_HEADER.finditer(markdown))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        body = markdown[m.start():end].strip()
        clauses.append(Clause(clause_id=m.group(1), action=m.group(2), text=body))
    return clauses


class PolicyIndex:
    def __init__(self, clauses: list[Clause]):
        self.clauses = clauses
        self._bm25 = BM25Okapi([tokenize(c.text) for c in clauses])

    def search(self, query: str, k: int = RETRIEVAL_TOP_K, min_score: float = RETRIEVAL_MIN_SCORE) -> list[dict]:
        tokens = tokenize(query)
        if not tokens or not self.clauses:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [
            {"clause_id": self.clauses[i].clause_id, "action": self.clauses[i].action,
             "score": round(float(scores[i]), 3), "text": self.clauses[i].text}
            for i in ranked if scores[i] >= min_score
        ]


class CaseNoteIndex:
    def __init__(self, notes: list[dict]):
        self.notes = notes

    def search(self, query: str, merchant_category: str, k: int = RETRIEVAL_TOP_K,
               min_score: float = RETRIEVAL_MIN_SCORE) -> list[dict]:
        pool = [n for n in self.notes if n["merchant_category"] == merchant_category]  # scope filter first
        tokens = tokenize(query)
        if not tokens or not pool:
            return []
        bm25 = BM25Okapi([tokenize(n["text"]) for n in pool])
        scores = bm25.get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [
            {"note_id": pool[i]["note_id"], "outcome": pool[i]["outcome"],
             "score": round(float(scores[i]), 3), "text": pool[i]["text"]}
            for i in ranked if scores[i] >= min_score
        ]


@lru_cache(maxsize=1)
def get_policy_index() -> PolicyIndex:
    return PolicyIndex(parse_policy(POLICY_PATH.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def get_case_note_index() -> CaseNoteIndex:
    notes = [json.loads(line) for line in CASE_NOTES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    return CaseNoteIndex(notes)
