"""Recheck selected chunks and expand authorized hierarchical parents for chat only."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.identity.auth import Principal
from securenexus.policy.classification import Classification, max_classification
from securenexus.retrieval.search import Hit, _allowed_docs_cte

MAX_SECTIONS = 3
MAX_CONTEXT_CHARS = 4000

_CONTEXT = text(_allowed_docs_cte(for_context=True) + """
    SELECT c.id, c.document_id, c.text, c.location, c.section_ord,
           ad.title, ad.version, ad.updated_at, ad.classification, c.classification AS chunk_class,
           CASE WHEN char_length(s.text) <= :budget THEN s.text END AS parent
    FROM chunks c
    JOIN allowed_docs ad ON ad.id = c.document_id
    JOIN users u ON u.id = :user_id AND u.tenant_id = c.tenant_id
    LEFT JOIN sections s ON c.strategy = 'hierarchical'
        AND s.document_id = c.document_id AND s.ord = c.section_ord AND s.location = c.location
    WHERE c.tenant_id = :tenant_id AND c.id = ANY(:chunk_ids)
      AND c.classification IN ('internal', 'confidential')
""")


def expand_context(
    session: Session,
    principal: Principal,
    hits: list[Hit],
    audit_hook: Callable[[str, list[str]], None] | None = None,
) -> list[Hit]:
    if not hits:
        return []
    rows = session.execute(_CONTEXT, {
        "tenant_id": principal.tenant_id,
        "user_id": principal.user_id,
        "doc_ids": sorted({h.document_id for h in hits}),
        "chunk_ids": [h.chunk_id for h in hits],
        "budget": MAX_CONTEXT_CHARS,
    }).mappings()
    current = {(r["document_id"], r["id"]): r for r in rows}
    accepted = []
    dropped = set()
    originals = Counter()
    classifications = {}
    parents: dict[tuple[str, int], str | None] = {}
    for hit in hits:
        row = current.get((hit.document_id, hit.chunk_id))
        # Reindexing can reuse chunk IDs. Do not splice new text into an old citation.
        if row is None or any(row[k] != getattr(hit, k) for k in (
            "title", "version", "updated_at", "location", "text"
        )):
            dropped.add(hit.document_id)
            continue
        # Collapsing a section must retain the strictest classification observed.
        classifications[hit.document_id] = max_classification([
            classifications.get(hit.document_id, Classification.INTERNAL), hit.classification,
            Classification(row["classification"]), Classification(row["chunk_class"]),
        ])
        key = (hit.document_id, row["section_ord"])
        accepted.append((key, hit))
        originals[key] += len(hit.text)
        parent = row["parent"]
        if not parent or hit.text == parent or hit.text not in parent:
            parents[key] = None
        else:
            parents.setdefault(key, parent)
    if audit_hook and dropped:
        audit_hook("reauth_drop", sorted(dropped))

    # Reserve all original evidence first. Only replace a whole group if it fits.
    used = sum(originals.values())
    selected = {}
    for key, parent in parents.items():
        if not parent:
            continue
        cost = len(parent) - originals[key]
        if used + cost <= MAX_CONTEXT_CHARS:
            selected[key] = parent
            used += cost
            if len(selected) == MAX_SECTIONS:
                break

    result = []
    emitted = set()
    for key, hit in accepted:
        classification = classifications[hit.document_id]
        if key not in selected:
            result.append(replace(hit, classification=classification))
        elif key not in emitted:
            result.append(replace(hit, text=selected[key], classification=classification))
            emitted.add(key)
    return result
