"""Measure complete game-studio evidence in the authorized top-five chunk context."""
import argparse
import json
from uuid import uuid4

import yaml

from datasets.game import CORPUS_DIR, CORPUS_REVISION
from evals.retrieval_metrics import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.agent.context import expand_context
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES
from securenexus.ingestion.parsers import parse_document
from securenexus.retrieval.search import hybrid_search


def has_evidence(hits, evidence):
    return all(any(hit.document_id == doc and all(term in hit.text for term in terms)
                   for hit in hits) for doc, _, *terms in evidence)


def run(args):
    questions = yaml.safe_load((CORPUS_DIR / 'questions.yaml').read_text())
    docs = json.loads((CORPUS_DIR / 'documents.json').read_text())
    sections = {d['id']: parse_document(d['source_type'], (CORPUS_DIR / d['file']).read_bytes())
                for d in docs}
    for q in questions:
        for doc, location, *terms in q['evidence']:
            if not any(s.location.endswith(location) and all(t in s.text for t in terms)
                       for s in sections[doc]):
                raise ValueError(f"Stale evidence in {q['id']}: {doc} / {location}")
    users = _build_principals(json.loads((CORPUS_DIR / 'org.json').read_text()))
    embedder = HashEmbedder() if args.embedder == 'hash' else BgeM3Embedder()
    cfg = Settings().model_copy(update={'embed_dim': embedder.dim,
                                        'demo_mode': 'fake' if args.embedder == 'hash' else 'live'})
    name = f'nexus_game_{uuid4().hex}'
    admin, engine, url = _create_isolated_db(cfg.database_url, name, embedder.dim)
    try:
        with session_scope(engine) as session:
            stats = load_dataset(session, CORPUS_DIR, embedder, cfg.model_copy(update={'database_url': url}),
                                 strategy=args.strategy, max_chars=args.size, overlap=args.overlap)
            rows = []
            for q in questions:
                principal = users[q['user']]
                hits = hybrid_search(session, principal, q['query'], embedder, k=5, per_document=2)
                expanded = expand_context(session, principal, hits)
                rows.append(dict(id=q['id'], kind=q['kind'], retrieved=has_evidence(hits, q['evidence']),
                                 expanded=has_evidence(expanded, q['evidence'])))
            return dict(revision=CORPUS_REVISION, embedder=embedder.name, strategy=args.strategy,
                        max_chars=args.size, overlap=args.overlap, **stats, questions=rows)
    finally:
        _drop_isolated_db(admin, engine, name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--embedder', choices=['hash', 'bge-m3'], default='hash')
    parser.add_argument('--strategy', choices=STRATEGIES)
    parser.add_argument('--size', type=int, default=800)
    parser.add_argument('--overlap', type=int, default=150)
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))
