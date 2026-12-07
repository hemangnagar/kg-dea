import csv
import pytest
from fastapi.testclient import TestClient
from inteldoc import cdr, store
from tests.test_workflow import corpus  # noqa: F401  (shared fixture)


def test_partner_records_generate_ingest_score_and_fuse(corpus):
    from inteldoc import app as web
    w, path = corpus
    out = cdr.generate(42, 1500, world=w, out=path / 'corpus/cdr')
    rows = list(csv.DictReader(open(out['path'])))
    assert len(rows) == 1500 and all(r['handling'] == 'U//LES' and r['provider'] == 'FBI' for r in rows)
    assert all(r['caller_label'].startswith('DEMO-TEL-') and r['callee_label'].startswith('DEMO-TEL-') for r in rows)
    assert cdr.generate(42, 1500, world=w, out=path / 'corpus/cdr2') and open(path / 'corpus/cdr2/fbi-cdr.csv').read() == open(out['path']).read()  # deterministic
    from inteldoc import attribution, pipeline
    # Before any attribution reporting: only numbers the sampled cables happen to mention can be tied to anyone.
    sparse = cdr.ingest(out['path'], world=w)
    before = cdr.score()
    assert sparse['records'] == 1500 and before['attribution_cables'] == 0
    # Add the telephone-attribution cables (offline drafter here), then attribute again from the reporting.
    main_score = pipeline.score()
    built = attribution.build_offline(w)
    assert built['built'] > 20
    result = cdr.ingest(out['path'], world=w)
    score = cdr.score()
    assert score['attribution_cables'] == built['built'] and score['numbers_with_reporting'] > before['numbers_with_reporting']
    assert score['parties_attributed'] > before['parties_attributed'] and 0 < result['both_parties_attributed'] < 1500
    assert score['records'] == 1500 and score['records_unattributed'] > 0 and score['records_one_attributed'] > 0  # reporting is incomplete on purpose
    assert 0.85 < score['attribution_accuracy'] < 1 and score['wrong_because_number_changed_hands'] > 0  # honest errors after handovers
    assert score['naive_first_report_accuracy'] < score['attribution_accuracy']
    assert score['attribution_statements_true'] == score['attribution_statements']  # the reporting itself is true to the world
    # The resolver uses reporting only: a number nobody reported on is never attributed, whatever the world knows.
    with store.connect() as db:
        reported = cdr.reports(db, w)
        for r in db.execute('SELECT caller_label,caller_person,caller_window,callee_label,callee_person FROM cdr'):
            assert r['caller_person'] is None or r['caller_label'] in reported
            assert r['callee_person'] is None or r['callee_label'] in reported
        basis = db.execute('SELECT caller_window FROM cdr WHERE caller_person IS NOT NULL LIMIT 1').fetchone()[0]
        assert '"cable"' in basis and '"gap_days"' in basis
        # Unattributed parties stay numbers: some call edges end on a phone identifier.
        kinds = {e['id']: e['kind'] for e in w['entities']}
        ends = [kinds[r[0]] + '>' + kinds[r[1]] for r in db.execute("SELECT subject,object FROM evidence WHERE predicate='called'")]
        assert 'person>person' in ends and ('person>identifier' in ends or 'identifier>person' in ends)
    # The supplemental cables do not move the main extraction scorecard.
    after_main = pipeline.score()
    for k in ['truth_edges', 'planted_edges', 'extracted_edges', 'true_positives', 'precision', 'world_recall']:
        assert after_main[k] == main_score[k], k
    web.world.cache_clear(); web.entities.cache_clear()
    client = TestClient(web.app)
    high = client.get('/api/explore?persona=secret&predicates=communications&kinds=person&limit=50').json()
    assert high['edges'] and all(e['predicate'] == 'called' and e['controls'] == 'LES' for e in high['edges'])
    low = client.get('/api/explore?persona=unclassified&predicates=communications&limit=50').json()
    assert low['edges'] == []  # LES-handled partner data is Secret-persona only
    assert not any(e['predicate'] == 'called' for e in client.get('/api/explore?persona=unclassified&limit=1500').json()['edges'])
    first = high['edges'][0]
    record = first['citations'][0]['cable']
    assert record.startswith('FBI-CDR-')
    view = client.get('/api/cdr/' + record).json()
    assert view['caller']['person'] == first['subject'] and view['callee']['person'] == first['object']
    assert view['caller']['basis']['cable'] and view['caller']['basis']['gap_days'] >= 0 and view['handling'] == 'Unclassified//FOUO'
    cited = client.get('/api/cables/' + view['caller']['basis']['cable']).json()  # the attribution is a real, openable cable paragraph
    assert any(p['number'] == view['caller']['basis']['paragraph'] for p in cited['paragraphs'])
    assert client.get('/api/cdr/' + record + '?persona=unclassified').status_code == 403
    name = web.entities()[first['subject']]['name']
    answer = client.post('/api/query', json={'question': f'Who did {name} call?', 'persona': 'secret'}).json()
    assert answer['facts'] and all(f['predicate'] == 'called' for f in answer['facts'])
    assert client.post('/api/query', json={'question': f'Who did {name} call?', 'persona': 'unclassified'}).json()['facts'] == []
    # Corroboration: some cable about two phone holders has calls in its window, visible at Secret only.
    with store.connect() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM cables WHERE state='validated'")]
    found = [i for i in ids if client.get('/api/cables/' + i).json().get('corroborating_calls')]
    assert found, 'expected at least one cable with corroborating calls'
    doc = client.get('/api/cables/' + found[0]).json()
    assert doc['corroborating_calls'][0]['records'] and doc['corroborating_calls'][0]['count'] >= 1
    assert client.get('/api/cables/' + found[0] + '?persona=unclassified').json()['corroborating_calls'] == []
    g = client.get('/api/export/graphml?persona=unclassified').content
    assert b'called' not in g
    assert client.get('/api/scorecard').json()['partner_cdr']['records'] == 1500
    web.world.cache_clear(); web.entities.cache_clear()
