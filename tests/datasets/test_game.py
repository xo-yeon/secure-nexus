import json

import yaml

from datasets.game import CORPUS_DIR
from securenexus.ingestion.parsers import parse_document


def load():
    docs = {d['id']: d for d in json.loads((CORPUS_DIR / 'documents.json').read_text(encoding='utf-8'))}
    questions = yaml.safe_load((CORPUS_DIR / 'questions.yaml').read_text(encoding='utf-8'))
    org = json.loads((CORPUS_DIR / 'org.json').read_text(encoding='utf-8'))
    return docs, questions, org


def principals(org, user):
    return {('user', user)} | {('group', m['group_id']) for m in org['memberships'] if m['user_id'] == user}


def readable(doc, who):
    return any((a['principal_type'], a['principal_id']) in who for a in doc['acl'])


def test_every_document_parses_and_every_label_is_readable_evidence():
    docs, questions, org = load()
    sections = {k: parse_document(d['source_type'], (CORPUS_DIR / d['file']).read_bytes()) for k, d in docs.items()}
    assert len(docs) == 74 and all(sections.values())
    assert [q['id'] for q in questions] == [f'G{n:02}' for n in range(1, len(questions) + 1)]
    for q in questions:
        for doc, location, *terms in q['evidence']:
            assert readable(docs[doc], principals(org, q['user'])), (q['id'], doc)
            # Search never returns restricted documents, so they cannot be expected evidence.
            assert docs[doc]['classification'] != 'restricted', (q['id'], doc)
            assert any(s.location.endswith(location) and all(t in s.text for t in terms)
                       for s in sections[doc]), (q['id'], doc, terms)


def test_restricted_documents_stay_closed_to_production_accounts():
    docs, _, org = load()
    for user in ('u_dev1', 'u_des1', 'u_qa1'):
        for doc in ('hr_salary_2027', 'hr_salary_band', 'hr_recruit', 'biz_kpi_q4', 'contract_publish'):
            assert not readable(docs[doc], principals(org, user)), (user, doc)
    assert not readable(docs['proj_north'], principals(org, 'u_dev3'))


def test_history_ledger_matches_change_records():
    from datasets.game import history

    lines = history.timelines()
    for rows in lines.values():
        assert [row[0] for row in rows] == sorted(row[0] for row in rows)
    ids = [change['id'] for change in history.C]
    assert len(ids) == len(set(ids))
    assert lines['cap_d'][-1][2:4] == ('20개', '15개')
    assert lines['cap_n'][-1][3] == '12개'
