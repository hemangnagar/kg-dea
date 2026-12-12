"""A second dataset served next to the default corpus: the request chooses, and nothing crosses between them."""
import json
import lzma
import pytest
from fastapi.testclient import TestClient
from tests.test_workflow import corpus  # noqa: F401  (shared fixture)

ENTITIES = [
    {'id': 'mail:Organization:acme', 'name': 'Acme Power', 'kind': 'organization', 'aliases': [], 'domain': 'mail:Organization:acme'},
    {'id': 'mail:Person:ana', 'name': 'Ana Ruiz', 'kind': 'person', 'aliases': ['ana.ruiz@acme.example'], 'domain': 'mail:Organization:acme'},
    {'id': 'mail:Person:ben', 'name': 'Ben Ode', 'kind': 'person', 'aliases': [], 'domain': ''},
    {'id': 'mail:Deal:tide', 'name': 'Project Tide', 'kind': 'deal', 'aliases': [], 'domain': ''},
]
EVIDENCE = [
    {'subject': 'mail:Person:ana', 'predicate': 'works_for', 'object': 'mail:Organization:acme', 'cable': 'm1@mail', 'paragraph': 0, 'date': '2001-03-02',
     'until_date': '', 'classification': 'U', 'controls': '', 'agency': 'ruiz-a', 'quote': 'Ana Ruiz, Acme Power'},
    {'subject': 'mail:Person:ana', 'predicate': 'party_to', 'object': 'mail:Deal:tide', 'cable': 'm1@mail', 'paragraph': 0, 'date': '2001-03-02',
     'until_date': '', 'classification': 'U', 'controls': '', 'agency': 'ruiz-a', 'quote': 'I will sign Project Tide on Friday'},
    {'subject': 'mail:Person:ana', 'predicate': 'emailed', 'object': 'mail:Person:ben', 'cable': '', 'paragraph': 0, 'date': '2001-01-05',
     'until_date': '2001-06-30', 'classification': 'U', 'controls': '', 'agency': 'ruiz-a', 'count': 17},
]
EMAILS = [{'cable': 'm1@mail', 'date': '2001-03-02T09:00:00', 'subject': 'Tide', 'from': ['ana.ruiz@acme.example'], 'to': ['ben@other.example'], 'cc': [],
           'agency': 'ruiz-a', 'folder': 'sent', 'path': 'ruiz-a/sent/1.'}]
FLAGS = [{'cable': 'm1@mail', 'flag': 'asks_to_take_offline', 'quote': 'call me instead'}]


@pytest.fixture
def two(corpus, tmp_path, monkeypatch):
    from inteldoc import app as web, store
    from scripts.import_dataset import build
    export, out, raw = tmp_path / 'export', tmp_path / 'mail', tmp_path / 'raw'
    export.mkdir()
    for name, rows in [('entities', ENTITIES), ('evidence', EVIDENCE), ('emails', EMAILS), ('flags', FLAGS)]:
        with lzma.open(export / f'{name}.jsonl.xz', 'wt') as f:
            f.write(''.join(json.dumps(r) + '\n' for r in rows))
    (raw / 'ruiz-a/sent').mkdir(parents=True)
    (raw / 'ruiz-a/sent/1.').write_text('From: ana.ruiz@acme.example\nSubject: Tide\n\nBen,\nI will sign Project Tide on Friday. call me instead.\nAna Ruiz, Acme Power\n')
    counts = build(export, out, 'mail', 'Mail (real data)', raw)
    assert counts == {'entities': 4, 'evidence': 3, 'skipped': 0, 'documents': 1, 'flags': 1}
    monkeypatch.setenv('INTELDOC_DATASETS', f'mail={out}')
    web.world.cache_clear(); web.entities.cache_clear(); web.BRIEFS.clear()
    yield TestClient(web.app), {'X-Dataset': 'mail'}
    web.world.cache_clear(); web.entities.cache_clear(); web.BRIEFS.clear()


def test_the_request_chooses_the_dataset(two):
    c, mail = two
    listed = c.get('/api/runtime').json()
    assert [d['id'] for d in listed['datasets']] == ['synthetic', 'mail'] and listed['dataset']['synthetic'] is True
    chosen = c.get('/api/runtime', headers=mail).json()
    assert chosen['dataset'] == {**chosen['dataset'], 'id': 'mail', 'label': 'Mail (real data)', 'synthetic': False}
    assert chosen['predicate_groups']['communications'] == ['emailed']
    assert c.get('/api/health', headers=mail).json() == {'status': 'ok', 'validated': 1, 'synthetic': False, 'dataset': 'mail'}
    assert c.get('/api/health?dataset=mail').json()['dataset'] == 'mail'
    assert c.get('/api/health').json()['synthetic'] is True
    assert c.get('/api/health', headers={'X-Dataset': 'nope'}).status_code == 404


def test_nothing_crosses_between_datasets(two):
    c, mail = two
    ours = {e['id'] for e in c.get('/api/entities', headers=mail).json()}
    assert ours == {e['id'] for e in ENTITIES}
    theirs = {e['id'] for e in c.get('/api/entities').json()}
    assert theirs and not theirs & ours
    assert c.get('/api/entity/mail:Person:ana').status_code == 404
    assert c.get(f'/api/entity/{sorted(theirs)[0]}', headers=mail).status_code == 404
    assert c.get('/api/cables/m1@mail').status_code == 404
    # Reading one dataset does not disturb the other's cached answers.
    before = c.get('/api/stats').json()
    c.get('/api/stats', headers=mail)
    assert c.get('/api/stats').json() == before


def test_cards_facts_and_documents_follow_the_dataset(two):
    c, mail = two
    card = c.get('/api/entity/mail:Person:ana', headers=mail).json()
    assert card['name'] == 'Ana Ruiz' and card['domain_name'] == 'Acme Power' and card['degree'] == 3
    edges = {e['predicate']: e for e in c.get('/api/graph/mail:Person:ana', headers=mail).json()['edges']}
    assert edges['party_to']['citations'] == [{'cable': 'm1@mail', 'paragraph': 0, 'mark': 'Unclassified', 'quote': 'I will sign Project Tide on Friday'}]
    assert edges['emailed']['count'] == 17 and edges['emailed']['citations'] == []  # a per-pair total has no single email
    deal = c.get('/api/graph/mail:Deal:tide', headers=mail).json()
    assert [(e['subject'], e['predicate']) for e in deal['edges']] == [('mail:Person:ana', 'party_to')]
    doc = c.get('/api/cables/m1@mail', headers=mail).json()
    assert doc['kind'] == 'email' and doc['from'] == 'ana.ruiz@acme.example' and doc['to'] == ['ben@other.example'] and doc['synthetic'] is False
    assert doc['full_text'] and 'sign Project Tide' in doc['paragraphs'][0]['text'] and doc['remarkable'] is False
    assert {q['quote'] for q in doc['quotes']} == {'Ana Ruiz, Acme Power', 'I will sign Project Tide on Friday'}
    assert doc['flags'] == [{'flag': 'asks_to_take_offline', 'quote': 'call me instead'}]
    answer = c.post('/api/query', json={'question': 'Who did Ana Ruiz email in 2001?'}, headers=mail).json()
    assert [f['predicate'] for f in answer['facts']] == ['emailed'] and [e['id'] for e in answer['entities']] == ['mail:Person:ana']
    assert c.get('/api/scorecard', headers=mail).json()['available'] is False
    assert c.get('/api/network', headers=mail).json()['calls'] == 17


def test_a_document_without_its_file_shows_the_quoted_sentences(two, tmp_path):
    c, mail = two
    (tmp_path / 'raw/ruiz-a/sent/1.').unlink()
    doc = c.get('/api/cables/m1@mail', headers=mail).json()
    assert doc['full_text'] is False and 'I will sign Project Tide on Friday' in doc['paragraphs'][0]['text']


def test_composed_brief_speaks_of_emails_for_an_email_dataset():
    from inteldoc import narrate
    names = {i: {'id': i, 'name': n, 'kind': 'person'} for i, n in [('a', 'Ann Lee'), ('b', 'Bo Ray')]}
    names['o'] = {'id': 'o', 'name': 'Acme', 'kind': 'organization'}
    fact = lambda s, p, o, d, n=1: {'subject': s, 'predicate': p, 'object': o, 'date': d, 'until_date': None, 'count': n}
    facts = [fact('a', 'emailed', 'b', '2001-05-01', 7), fact('a', 'works_for', 'o', '2001-04-02'), fact('a', 'works_for', 'o', '2001-03-01')]
    text = ' '.join(p['text'] for p in narrate.compose('q', facts, names, 'secret', 2, ['x'], 0, 'email', ('emailed',)))
    assert 'Ann Lee emailed Bo Ray 7 times' in text and 'drawn from 2 emails and the email headers' in text
    assert 'The same is said in 1 other email.' in text
    assert not any(w in text.lower() for w in ('cable', 'call', 'reporting'))


def test_statements_keep_counts_for_an_email_dataset():
    from inteldoc import narrate
    names = {i: {'id': i, 'name': n, 'kind': 'person'} for i, n in [('a', 'Ann Lee'), ('b', 'Bo Ray')]}
    names['o'] = {'id': 'o', 'name': 'Acme', 'kind': 'organization'}
    fact = lambda s, p, o, d, n: {'subject': s, 'predicate': p, 'object': o, 'date': d, 'until_date': None, 'count': n}
    items = narrate.statements([fact('a', 'emailed', 'b', '2001-05-01', 7), fact('a', 'works_for', 'o', '2001-04-02', 3)], names, ('emailed',), 'email')
    assert items[0]['text'] == 'Ann Lee emailed Bo Ray 7 times, most recently on 2001-05-01.'
    assert items[1]['text'] == 'Ann Lee worked for Acme (latest email dated 2001-04-02). The same is said in 2 other emails.'
    assert narrate.statements([fact('a', 'emailed', 'b', '2001-05-01', 7)], names)[0]['text'] == 'Ann Lee emailed Bo Ray on 2001-05-01.'
