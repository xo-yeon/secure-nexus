"""Shared retrieval cohorts and metrics. One row per question."""
from collections import defaultdict
from typing import Any

from securenexus.identity.auth import Principal


def _build_principals(org: dict[str, Any]) -> dict[str, Principal]:
    groups_by_user: dict[str, set[str]] = {}
    for m in org["memberships"]:
        groups_by_user.setdefault(m["user_id"], set()).add(m["group_id"])
    roles_by_user: dict[str, set[str]] = {}
    for r in org["roles"]:
        roles_by_user.setdefault(r["user_id"], set()).add(r["role"])
    return {
        u["id"]: Principal(
            u["id"],
            u["tenant_id"],
            frozenset(groups_by_user.get(u["id"], set())),
            frozenset(roles_by_user.get(u["id"], set())),
        )
        for u in org["users"]
    }


def _summarize_subset(rows: list[dict[str, float]]) -> dict[str, Any]:
    if not rows:
        return {"count": 0, "recall@5": 0.0, "mrr": 0.0, "hit@1": 0.0}
    return {
        "count": len(rows),
        "hit@1": round(sum(r["hit@1"] for r in rows) / len(rows), 4),
        "recall@5": round(sum(r["recall@5"] for r in rows) / len(rows), 4),
        "mrr": round(sum(r["mrr"] for r in rows) / len(rows), 4),
    }


def breakdown(queries, samples, categories):
    groups = defaultdict(list)
    by_category = defaultdict(list)
    for q, row in zip(queries, samples, strict=True):
        for category in {categories[doc_id] for doc_id in q["relevant_doc_ids"]}:
            by_category[category].append(row)
        public = "split" in q
        groups["public" if public else "synthetic"].append(row)
        kind = q.get("query_type")
        if public and kind in ("api_term", "korean_paraphrase"):
            groups["public_terms" if kind == "api_term" else "public_paraphrases"].append(row)
        if kind in ("id_query", "korean_paraphrase"):
            groups[kind].append(row)
    return {
        "by_category": {key: _summarize_subset(rows) for key, rows in by_category.items()},
        **{key: _summarize_subset(groups[key]) for key in (
            "synthetic", "public", "public_terms", "public_paraphrases", "id_query", "korean_paraphrase",
        )},
    }
