from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from math import isfinite
from time import perf_counter
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.db import validate_embed_dimensions
from securenexus.embeddings.base import Embedder
from securenexus.identity.auth import Principal
from securenexus.ingestion.pipeline import PolicyViolation
from securenexus.policy.access import AclEntry, can_read
from securenexus.policy.classification import Classification
from securenexus.retrieval.rerank import Reranker
from securenexus.retrieval.selective import SelectiveReranker
from securenexus.retrieval.temporal import asked_day, fits, transition

RRF_K = 60
SUPERSEDED_PENALTY = 0.5
# Evidence that says it was in effect at the asked time, or that it was not.
# A quarter keeps even a two-leg match below any single-leg candidate that is not ruled out.
IN_TIME_BOOST = 2.0
OFF_TIME_PENALTY = 0.25
SearchObserver = Callable[[Literal["search_start", "reauth_start", "reauth_done"]], None]


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    document_id: str
    title: str
    location: str
    text: str
    classification: Classification
    version: int
    updated_at: datetime
    is_latest: bool
    score: float
    family_id: str | None = None
    # Chat-only verification metadata. Marking an intact row does not change the evidence.
    is_table_row: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class SearchOptions:
    legs: frozenset[Literal["vector", "keyword"]] = frozenset({"vector", "keyword"})
    fusion: Literal["rrf", "weighted"] = "rrf"
    alpha: float = 0.5
    mmr_lambda: float | None = None
    exact: bool = False
    candidates: int = 20
    # Opt out to compare against ranking that ignores when a value was in effect.
    time_aware: bool = True


def _allowed_docs_cte(*, for_context: bool = False, refresh_groups: bool = False) -> str:
    # Use the current memberships for reauthorization and context expansion.
    groups = ":group_ids"
    # Window over searchable, readable representatives before any leg's LIMIT.
    # Context expansion is scoped to already ranked hits and needs no window.
    latest = "" if for_context else """
        , (d.family_id IS NULL OR d.version = MAX(d.version) OVER (PARTITION BY d.family_id)) AS is_latest
    """
    scope = "AND d.id = ANY(:doc_ids)" if for_context else """
        AND EXISTS (
            SELECT 1 FROM chunks indexed
            WHERE indexed.document_id = d.id AND indexed.tenant_id = d.tenant_id
              AND indexed.classification IN ('internal', 'confidential')
        )
    """
    if for_context or refresh_groups:
        groups = """
            SELECT m.group_id FROM memberships m
            JOIN groups g ON g.id = m.group_id AND g.tenant_id = :tenant_id
            WHERE m.user_id = :user_id
        """
    return f"""
WITH allowed_docs AS MATERIALIZED (
    SELECT d.id, d.title, d.version, d.updated_at, d.classification,
           d.tenant_id, d.deleted_at, d.family_id {latest}
    FROM documents d
    WHERE d.tenant_id = :tenant_id
      AND d.deleted_at IS NULL
      AND d.classification IN ('internal', 'confidential')
      AND d.duplicate_of IS NULL
      {scope}
      AND EXISTS (
          SELECT 1
          FROM document_acl a
          WHERE a.document_id = d.id
            AND a.effect = 'allow'
            AND (
                (a.principal_type = 'user' AND a.principal_id = :user_id)
                OR (a.principal_type = 'group' AND a.principal_id = ANY({groups}))
            )
      )
      AND NOT EXISTS (
          SELECT 1
          FROM document_acl a
          WHERE a.document_id = d.id
            AND a.effect = 'deny'
            AND (
                (a.principal_type = 'user' AND a.principal_id = :user_id)
                OR (a.principal_type = 'group' AND a.principal_id = ANY({groups}))
            )
      )
)
"""


_ALLOWED_DOCS_CTE = _allowed_docs_cte()


def _format_vector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def _row_to_hit(row: dict, score: float) -> Hit:
    return Hit(
        chunk_id=row["chunk_id"],
        document_id=row["document_id"],
        title=row["title"],
        location=row["location"],
        text=row["text"],
        classification=Classification(row["classification"]),
        version=int(row["version"]),
        updated_at=row["updated_at"],
        is_latest=row["is_latest"],
        score=score,
        family_id=row["family_id"],
    )


def _tokens(value: str) -> set[str]:
    return set(re.split(r"[^A-Z0-9_-]+", unicodedata.normalize("NFKC", value).upper()))


def _identifiers(query: str) -> set[str]:
    return {
        token for token in _tokens(query)
        if re.fullmatch(r"[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)+", token)
        and re.search(r"[0-9]", token)
    }


def _priority(hit: Hit, identifiers: set[str]) -> tuple[int, int]:
    title = _tokens(hit.title)
    if identifiers <= title:
        return (0, 0)
    count = len(identifiers & (title | _tokens(hit.text)))
    return (1, -count)


_VERSION = re.compile(r"(?<![A-Z0-9_-])V([0-9]+)(?![A-Z0-9_-]|\.[0-9])")


def requested_versions(query: str) -> set[str]:
    return set(_VERSION.findall(unicodedata.normalize("NFKC", query).upper()))


def _prefer_requested_version(
    query: str, hits: list[Hit], identifiers: set[str],
) -> None:
    """Reorder only sibling slots in the same identifier tier, never add candidates."""
    versions = requested_versions(query)
    if len(versions) != 1:
        return
    requested = versions.pop()
    slots: dict[tuple[str, tuple[int, int]], list[int]] = defaultdict(list)
    for i, hit in enumerate(hits):
        family = hit.family_id
        if family is not None:
            tier = _priority(hit, identifiers) if identifiers else (1, 0)
            slots[family, tier].append(i)
    for positions in slots.values():
        siblings = [hits[i] for i in positions]
        siblings.sort(key=lambda h: str(h.version) != requested)
        for i, hit in zip(positions, siblings, strict=True):
            hits[i] = hit


def _fetch_identifier_candidates(
    session: Session, principal: Principal, identifiers: set[str], candidates: int
) -> list[dict]:
    # Match complete tokens in authorized chunks even outside both RRF lists.
    sql = text(
        _ALLOWED_DOCS_CTE
        + """
        SELECT c.id AS chunk_id, c.document_id, ad.title, c.location, c.text,
               c.classification, ad.version, ad.updated_at, ad.family_id, ad.is_latest
        FROM chunks c
        JOIN allowed_docs ad ON ad.id = c.document_id
        CROSS JOIN LATERAL (
            SELECT count(*) AS matched, bool_and(token = ANY(parts.title)) AS title_all
            FROM unnest(CAST(:ids AS text[])) AS q(token)
            CROSS JOIN LATERAL (
                SELECT regexp_split_to_array(upper(normalize(ad.title, NFKC)) COLLATE "C",
                                             '[^A-Z0-9_-]+') AS title,
                       regexp_split_to_array(upper(normalize(c.text, NFKC)) COLLATE "C",
                                             '[^A-Z0-9_-]+') AS body
            ) parts
            WHERE token = ANY(parts.title) OR token = ANY(parts.body)
        ) matches
        WHERE c.tenant_id = :tenant_id
          AND c.classification IN ('internal', 'confidential')
          AND matches.matched > 0
        ORDER BY matches.matched DESC, (matches.matched = cardinality(CAST(:ids AS text[])) AND matches.title_all) DESC, c.id ASC
        LIMIT :candidates
        """
    )
    rows = session.execute(sql, {
        "tenant_id": principal.tenant_id,
        "user_id": principal.user_id,
        "group_ids": sorted(principal.group_ids),
        "ids": sorted(identifiers),
        "candidates": candidates,
    })
    return [dict(row) for row in rows.mappings()]


def _vector_sql(*, index_order: bool = False, exact: bool = False):
    # The isolated ANN probe needs a single distance key for the index.
    # It sorts boundary ties by chunk ID before truncation in the evaluator.
    # Keep exact scans distinct even if a driver reuses a generic prepared plan.
    order = "(c.embedding <=> CAST(:qvec AS vector)) + 0" if exact else "distance"
    limit = " FETCH FIRST :candidates ROWS WITH TIES" if index_order else ", c.id ASC LIMIT :candidates"
    return text(
        _ALLOWED_DOCS_CTE
        + f"""
        SELECT
            c.id AS chunk_id,
            c.document_id,
            ad.title,
            c.location,
            c.text,
            c.classification,
            ad.version,
            ad.updated_at,
            ad.family_id,
            ad.is_latest,
            (c.embedding <=> CAST(:qvec AS vector)) AS distance
        FROM chunks c
        JOIN allowed_docs ad ON ad.id = c.document_id
        WHERE c.tenant_id = :tenant_id
          AND c.classification IN ('internal', 'confidential')
        ORDER BY {order} ASC{limit}
        """
    )


def _vector_params(principal: Principal, qvec: str, candidates: int) -> dict:
    return {
        "tenant_id": principal.tenant_id,
        "user_id": principal.user_id,
        "group_ids": sorted(principal.group_ids),
        "qvec": qvec,
        "candidates": candidates,
    }


@contextmanager
def _exact_scan(session: Session):
    # Limit the override to this statement, even for callers sharing a transaction.
    # On SQL failure the savepoint also rolls back SET LOCAL.
    with session.connection().begin_nested():
        previous = session.scalar(text("SHOW enable_indexscan"))
        session.execute(text("SET LOCAL enable_indexscan = off"))
        yield
        session.execute(text("SELECT set_config('enable_indexscan', :value, true)"), {"value": previous})


def _fetch_vector_candidates(
    session: Session,
    principal: Principal,
    query: str,
    embedder: Embedder,
    candidates: int,
    exact: bool = False,
) -> list[dict]:
    if not embedder.is_private:
        raise PolicyViolation("Query embedding must use an approved private embedder")
    validate_embed_dimensions(session, embedder=embedder, require_db_initialized=True)
    qvec = _format_vector(embedder.embed([query])[0])

    params = _vector_params(principal, qvec, candidates)
    with _exact_scan(session) if exact else nullcontext():
        return [dict(row) for row in session.execute(_vector_sql(exact=exact), params).mappings()]


def _fetch_keyword_candidates(
    session: Session,
    principal: Principal,
    query: str,
    candidates: int,
) -> list[dict]:
    sql = text(
        _ALLOWED_DOCS_CTE
        + """
        SELECT
            c.id AS chunk_id,
            c.document_id,
            ad.title,
            c.location,
            c.text,
            c.classification,
            ad.version,
            ad.updated_at,
            ad.family_id,
            ad.is_latest,
            word_similarity(:query, c.embed_text) AS trgm_score
        FROM chunks c
        JOIN allowed_docs ad ON ad.id = c.document_id
        WHERE c.tenant_id = :tenant_id
          AND c.classification IN ('internal', 'confidential')
          AND word_similarity(:query, c.embed_text) > 0.1
        ORDER BY word_similarity(:query, c.embed_text) DESC, c.id ASC
        LIMIT :candidates
        """
    )
    rows = (
        session.execute(
            sql,
            {
                "tenant_id": principal.tenant_id,
                "user_id": principal.user_id,
                "group_ids": sorted(principal.group_ids),
                "query": query,
                "candidates": candidates,
            },
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def _reauthorize_hits(
    session: Session,
    principal: Principal,
    hits: list[Hit],
    audit_hook: Callable[[str, list[str]], None] | None,
) -> list[Hit]:
    if not hits:
        return []

    doc_ids = sorted({h.document_id for h in hits})
    doc_rows = (
        session.execute(
            text(
                _allowed_docs_cte(refresh_groups=True) + """
                SELECT id, tenant_id, deleted_at, classification, version, is_latest
                FROM allowed_docs WHERE id = ANY(:doc_ids)
                """
            ),
            {"doc_ids": doc_ids, "tenant_id": principal.tenant_id, "user_id": principal.user_id},
        )
        .mappings()
        .all()
    )
    docs_by_id = {r["id"]: dict(r) for r in doc_rows}

    acl_rows = session.execute(
        text(
            """
            SELECT document_id, principal_type, principal_id, effect
            FROM document_acl
            WHERE document_id = ANY(:doc_ids)
            """
        ),
        {"doc_ids": doc_ids},
    ).fetchall()
    acl_by_doc: dict[str, list[AclEntry]] = {doc_id: [] for doc_id in doc_ids}
    for doc_id, p_type, p_id, effect in acl_rows:
        acl_by_doc[doc_id].append(AclEntry(p_type, p_id, effect))

    verified: list[Hit] = []
    dropped_doc_ids: list[str] = []
    for hit in hits:
        doc = docs_by_id.get(hit.document_id)
        if doc is None or doc["version"] != hit.version:
            dropped_doc_ids.append(hit.document_id)
            continue
        if doc["classification"] == Classification.RESTRICTED.value:
            dropped_doc_ids.append(hit.document_id)
            continue
        decision = can_read(
            principal,
            doc["tenant_id"],
            acl_by_doc.get(hit.document_id, []),
            doc["deleted_at"] is not None,
        )
        if not decision.allowed:
            dropped_doc_ids.append(hit.document_id)
            continue
        verified.append(replace(
            hit, classification=Classification(doc["classification"]), is_latest=doc["is_latest"],
        ))

    if dropped_doc_ids and audit_hook is not None:
        seen: set[str] = set()
        for doc_id in dropped_doc_ids:
            if doc_id not in seen:
                seen.add(doc_id)
                audit_hook("reauth_drop", [doc_id])

    return verified


def _limit_chunks(hits: list[Hit], per_document: int) -> list[Hit]:
    counts: Counter[str] = Counter()
    selected: list[Hit] = []
    for hit in hits:
        if counts[hit.document_id] < per_document:
            counts[hit.document_id] += 1
            selected.append(hit)
    return selected


def _pair_similarities(
    session: Session, principal: Principal, hits: list[Hit],
) -> dict[tuple[str, str], float]:
    """Compute each cosine once in Postgres, without returning embeddings."""
    if len(hits) < 2:
        return {}
    rows = session.execute(text(_allowed_docs_cte(for_context=True) + """
        , pool AS MATERIALIZED (
            SELECT c.id, c.embedding FROM chunks c
            JOIN allowed_docs ad ON ad.id = c.document_id
            WHERE c.tenant_id = :tenant_id AND c.id = ANY(:chunk_ids)
              AND c.classification IN ('internal', 'confidential')
        )
        SELECT a.id, b.id, 1 - (a.embedding <=> b.embedding)
        FROM pool a JOIN pool b ON a.id < b.id
    """), {
        "tenant_id": principal.tenant_id, "user_id": principal.user_id,
        "doc_ids": sorted({h.document_id for h in hits}),
        "chunk_ids": [h.chunk_id for h in hits],
    })
    return {tuple(sorted((a, b))): cosine if isfinite(cosine) else 0.0 for a, b, cosine in rows}


def _mmr(
    pool: list[Hit], similarities: dict[tuple[str, str], float],
    weight: float, identifiers: set[str],
) -> list[Hit]:
    """Keep the first ranked hit, then trade relevance for novelty within identifier tiers."""
    if len(pool) < 2 or weight == 1:
        return pool
    low = min(h.score for h in pool)
    span = max(h.score for h in pool) - low
    relevance = {h.chunk_id: (h.score - low) / (span or 1) for h in pool}
    tiers = {h.chunk_id: _priority(h, identifiers) if identifiers else (1, 0) for h in pool}
    redundancy = {h.chunk_id: -1.0 for h in pool}

    def key(hit: Hit) -> tuple[tuple[int, int], float]:
        cid = hit.chunk_id
        return tiers[cid], (1 - weight) * redundancy[cid] - weight * relevance[cid]

    chosen, remaining = pool[:1], pool[1:]
    while remaining:
        last = chosen[-1].chunk_id
        for hit in remaining:
            cid = hit.chunk_id
            cosine = similarities[tuple(sorted((last, cid)))]
            redundancy[cid] = max(redundancy[cid], cosine)

        best = min(remaining, key=key)  # Stable ties preserve fusion/reranker order.
        chosen.append(best)
        remaining.remove(best)
    return chosen


def hybrid_search(
    session: Session,
    principal: Principal,
    query: str,
    embedder: Embedder,
    k: int = 5,
    reranker: Reranker | SelectiveReranker | None = None,
    options: SearchOptions = SearchOptions(),
    audit_hook: Callable[[str, list[str]], None] | None = None,
    *,
    per_document: int = 1,
    _before_reauth: Callable[[], None] | None = None,
    on_stage: SearchObserver | None = None,
    received: float | None = None,
) -> list[Hit]:
    if received is None:
        received = perf_counter()
    vector_weight = keyword_weight = 1.0
    if options.fusion == "weighted":
        if options.legs != {"vector", "keyword"} or not 0 < options.alpha < 1:
            raise ValueError("Weighted RRF requires both legs and 0 < alpha < 1")
        vector_weight, keyword_weight = options.alpha, 1 - options.alpha
    elif options.fusion != "rrf":
        raise ValueError("Unknown fusion method")
    if options.mmr_lambda is not None and not 0 <= options.mmr_lambda <= 1:
        raise ValueError("mmr_lambda must be between 0 and 1")
    if options.exact and "vector" not in options.legs:
        raise ValueError("exact requires the vector leg")
    if not options.legs:
        raise ValueError("options.legs must include at least one leg")
    if k <= 0 or not query or not query.strip():
        return []

    if on_stage is not None:
        on_stage("search_start")
    candidate_budget = max(options.candidates, k)
    vec_rows: list[dict] = []
    kw_rows: list[dict] = []

    if "vector" in options.legs:
        vec_rows = _fetch_vector_candidates(
            session, principal, query, embedder, candidate_budget, options.exact,
        )
    if "keyword" in options.legs:
        kw_rows = _fetch_keyword_candidates(session, principal, query, candidate_budget)

    rows_by_chunk: dict[str, dict] = {}
    scores: dict[str, float] = {}

    for rank, row in enumerate(vec_rows, start=1):
        cid = row["chunk_id"]
        rows_by_chunk[cid] = row
        scores[cid] = scores.get(cid, 0.0) + vector_weight / (RRF_K + rank)

    for rank, row in enumerate(kw_rows, start=1):
        cid = row["chunk_id"]
        rows_by_chunk[cid] = row
        scores[cid] = scores.get(cid, 0.0) + keyword_weight / (RRF_K + rank)

    hybrid = options.legs == {"vector", "keyword"}
    identifiers = _identifiers(query) if hybrid else set()
    if identifiers:
        for row in _fetch_identifier_candidates(session, principal, identifiers, candidate_budget):
            cid = row["chunk_id"]
            rows_by_chunk[cid] = row
            scores.setdefault(cid, 0.0)

    aware = hybrid and options.time_aware
    day = asked_day(query, date.today()) if aware else None
    states_both = transition(query) if aware else None

    def adjusted_score(cid: str, latest: bool) -> float:
        # Preserve unmodified single-leg baselines and retain raw scores for rechecks.
        score = scores[cid]
        if hybrid and not latest:
            score *= SUPERSEDED_PENALTY
        body = rows_by_chunk[cid]["text"]
        covered = fits(body, day) if day is not None else None
        if covered is not None:
            score *= IN_TIME_BOOST if covered else OFF_TIME_PENALTY
        if states_both and not states_both(body):
            score *= SUPERSEDED_PENALTY
        return score

    fused = [
        _row_to_hit(row, adjusted_score(cid, row["is_latest"]))
        for cid, row in rows_by_chunk.items()
    ]
    fused.sort(key=lambda h: (-h.score, h.chunk_id))

    if reranker is not None and not isinstance(reranker, SelectiveReranker):
        fused = reranker.rerank(query, fused, len(fused))

    if identifiers:
        # Stable sort preserves reranker/RRF order within each match group.
        fused.sort(key=lambda hit: _priority(hit, identifiers))

    if isinstance(reranker, SelectiveReranker):
        # Freeze each document's original evidence before moving representatives.
        # Keep every document for reauthorization and backfill, including beyond k.
        fused = _limit_chunks(fused, per_document)
        agreed = bool(
            vec_rows and kw_rows and fused
            and vec_rows[0]["document_id"] == kw_rows[0]["document_id"] == fused[0].document_id
        )
        fused = reranker.reorder(
            query, fused, received=received, agreed=agreed,
            priority=lambda h: _priority(h, identifiers) if identifiers else (1, 0),
        )

    # Prepare only the bounded pool. Never let a revoked candidate penalize
    # surviving results, and keep the full ranking available for backfill.
    diversified = None
    if options.mmr_lambda is not None and options.mmr_lambda < 1 and k > 1:
        ordered = fused.copy()
        if hybrid:
            _prefer_requested_version(query, ordered, identifiers)
        pool = _limit_chunks(ordered, per_document)[:candidate_budget]
        similarities = _pair_similarities(session, principal, pool)
        # A missing pair indicates a change during the ACL-filtered similarity query.
        if len(similarities) == len(pool) * (len(pool) - 1) // 2:
            diversified = _mmr(pool, similarities, options.mmr_lambda, identifiers)

    if _before_reauth is not None:
        _before_reauth()

    if on_stage is not None:
        on_stage("reauth_start")
    verified = _reauthorize_hits(session, principal, fused, audit_hook)
    # If access changed, discard stale reranking and use the corrected RRF order.
    latest_changed = hybrid and any(
        h.is_latest != rows_by_chunk[h.chunk_id]["is_latest"] for h in verified
    )
    if latest_changed:
        verified = [replace(h, score=adjusted_score(h.chunk_id, h.is_latest)) for h in verified]
        verified.sort(key=lambda h: (-h.score, h.chunk_id))
        if identifiers:
            verified.sort(key=lambda h: _priority(h, identifiers))
    elif diversified is not None and len(verified) == len(fused):
        # Keep only fresh, verified Hit objects. Discard the MMR order on revocation.
        by_id = {h.chunk_id: h for h in verified}
        verified = [by_id[h.chunk_id] for h in diversified]
    if hybrid:
        _prefer_requested_version(query, verified, identifiers)
    if on_stage is not None:
        on_stage("reauth_done")
    return _limit_chunks(verified, per_document)[:k]


def vector_search(
    session: Session,
    principal: Principal,
    query: str,
    embedder: Embedder,
    k: int = 5,
) -> list[Hit]:
    return hybrid_search(
        session,
        principal,
        query,
        embedder,
        k=k,
        options=SearchOptions(legs=frozenset({"vector"})),
    )
