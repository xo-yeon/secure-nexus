"""Score questions that depend on when a value was in effect, with and without time-aware ranking."""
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
from securenexus.retrieval.search import SearchOptions, hybrid_search


def rank_of(hits, accept):
    """1-based position of the first chunk that satisfies any accepted evidence, else None."""
    for rank, hit in enumerate(hits, start=1):
        if any(hit.document_id == doc and all(term in hit.text for term in terms) for doc, *terms in accept):
            return rank
    return None


def run(args):
    questions = yaml.safe_load((CORPUS_DIR / 'time_questions.yaml').read_text(encoding='utf-8'))
    users = _build_principals(json.loads((CORPUS_DIR / 'org.json').read_text(encoding='utf-8')))
    embedder = HashEmbedder() if args.embedder == 'hash' else BgeM3Embedder()
    cfg = Settings().model_copy(update={'embed_dim': embedder.dim,
                                        'demo_mode': 'fake' if args.embedder == 'hash' else 'live'})
    name = f'nexus_time_{uuid4().hex}'
    admin, engine, url = _create_isolated_db(cfg.database_url, name, embedder.dim)
    try:
        with session_scope(engine) as session:
            load_dataset(session, CORPUS_DIR, embedder, cfg.model_copy(update={'database_url': url}))
            rows = []
            for question in questions:
                principal = users[question['user']]
                row = dict(id=question['id'], kind=question['kind'])
                for label, time_aware in (('before', False), ('after', True)):
                    hits = hybrid_search(session, principal, question['query'], embedder, k=5, per_document=2,
                                         options=SearchOptions(time_aware=time_aware))
                    row[label] = rank_of(expand_context(session, principal, hits), question['accept'])
                rows.append(row)
            return dict(revision=CORPUS_REVISION, embedder=embedder.name, questions=rows)
    finally:
        _drop_isolated_db(admin, engine, name)


def summarize(rows, label):
    return {'top1': sum(row[label] == 1 for row in rows), 'top5': sum(row[label] is not None for row in rows), 'n': len(rows)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--embedder', choices=['hash', 'bge-m3'], default='hash')
    result = run(parser.parse_args())
    for split, parity in (('dev', 1), ('holdout', 0)):
        rows = [row for row in result['questions'] if int(row['id'][1:]) % 2 == parity]
        result[split] = {label: summarize(rows, label) for label in ('before', 'after')}
    print(json.dumps(result, ensure_ascii=False, indent=2))
