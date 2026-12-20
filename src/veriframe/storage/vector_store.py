import hashlib
import math
from typing import Any

from veriframe.state.models import ClaimNode


class VerifiedClaimVectorStore:
    """RAG index restricted strictly to VERIFIED claims above confidence threshold."""

    def __init__(
        self, embedding_model: str = "all-MiniLM-L6-v2", use_local_encoder: bool = False
    ) -> None:
        self.embedding_model_name = embedding_model
        self._encoder: Any = None
        self._records: list[dict[str, Any]] = []
        self._vectors: list[list[float]] = []

        if use_local_encoder:
            try:
                from sentence_transformers import SentenceTransformer

                self._encoder = SentenceTransformer(embedding_model)
            except Exception:
                self._encoder = None

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._encoder is not None:
            emb = self._encoder.encode(texts, normalize_embeddings=True)
            return [row.tolist() for row in emb]

        # Deterministic hashed bag-of-tokens fallback for instant local/test runs
        dim = 64
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * dim
            for token in text.lower().split():
                h = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16) % dim
                vec[h] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append([x / norm for x in vec])
        return out

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b))

    def index_verified_claims(
        self, claims: list[ClaimNode], min_confidence: float = 0.65
    ) -> int:
        eligible = [
            c
            for c in claims
            if c.verification_status == "VERIFIED" and c.confidence_score >= min_confidence
        ]
        self._records = [
            {
                "claim_id": c.claim_id,
                "statement": c.statement,
                "claim_type": c.claim_type,
                "horizon": c.horizon,
                "confidence_score": c.confidence_score,
                "entities": c.entities,
                "affected_groups": c.affected_groups,
                "supporting_source_ids": c.supporting_source_ids,
            }
            for c in eligible
        ]
        self._vectors = self._embed([c.statement for c in eligible])
        return len(self._records)

    def retrieve(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        if not self._records:
            return []
        q_vec = self._embed([query])[0]
        scored = [
            (self._cosine(q_vec, vec), rec)
            for vec, rec in zip(self._vectors, self._records)
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {**rec, "similarity": round(score, 4)}
            for score, rec in scored[:top_k]
        ]
