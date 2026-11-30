"""Parity of the Neo4j graph store with the in-memory edge list. Needs a live server:
INTELDOC_NEO4J_URI, INTELDOC_NEO4J_PASSWORD, and INTELDOC_CORPUS_DIR pointing at the corpus loaded with
`python -m scripts.demo neo4j`. Skipped otherwise."""
import os
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not os.environ.get('INTELDOC_NEO4J_URI'), reason='no Neo4j server configured')


def key(r):
    return (r['cable'], r['paragraph'], r['subject'], r['predicate'], r['object'], r['date'], r['until_date'] or '', r['classification'], r['controls'] or '', r['agency'])


@pytest.fixture
def web():
    from inteldoc import app as web, neo, marks, aliases
    marks.clear(); aliases.clear(); web.bump_version(); neo.reset_state()
    assert neo.ready(), 'Neo4j is not loaded with this corpus: run python -m scripts.demo neo4j'
    neo.apply_marks({})
    yield web
    marks.clear(); aliases.clear(); web.bump_version(); neo.apply_marks({})


def test_traversals_match_the_in_memory_graph(web):
    from inteldoc import neo
    for persona in ['secret', 'unclassified']:
        rows = web.visible(persona)
        for ids, hops in [(['org-01'], 1), (['org-01'], 2), (['p-anzures-y'], 2), (['org-02', 'org-03'], 3), (['cor-nogales'], 1)]:
            ids = [i for i in ids if i in web.allowed_ids(persona)]
            assert sorted(map(key, neo.neighborhood_rows(persona, ids, hops))) == sorted(map(key, web.neighborhood(rows, ids, hops))), (persona, ids, hops)
    # Filters: predicates, agencies, year window and node kinds, as the explorer sends them.
    filtered = web.filtered_rows('secret', 'structure', 2015, 2018, 'DEA,FBI', 'organization,person,corridor')
    got = neo.neighborhood_rows('secret', ['org-01'], 2, predicates=set(web.PREDICATE_GROUPS['structure']), agencies={'DEA', 'FBI'}, lo='2015-01-01', hi='2018-12-31', kinds={'organization', 'person', 'corridor'})
    assert sorted(map(key, got)) == sorted(map(key, web.neighborhood(filtered, ['org-01'], 2))) and got


def test_endpoints_agree_with_and_without_neo4j(web, monkeypatch):
    from inteldoc import neo
    c = TestClient(web.app)
    calls = [('post', '/api/query', {'question': 'Which companies connect to Bruma del Cobre?', 'persona': 'secret'}),
             ('post', '/api/query', {'question': 'Who led Bruma del Cobre in 2021?', 'persona': 'unclassified'}),
             ('post', '/api/query', {'question': 'Who did Lorena Mijares Ocampo call in 2016?', 'persona': 'secret'}),
             ('get', '/api/graph/org-01?persona=secret', None),
             ('get', '/api/explore?persona=secret&center=p-anzures-y&hops=2&predicates=structure&kinds=organization,person,company', None),
             ('get', '/api/explore?persona=unclassified&hops=1&predicates=events&year_from=2018&year_to=2020', None)]
    def fetch():
        return [(c.post(u, json=b) if m == 'post' else c.get(u)).json() for m, u, b in calls]
    with_neo = fetch()
    assert c.get('/api/runtime').json()['graph_store'].startswith('Neo4j')
    monkeypatch.setattr(neo, 'ready', lambda: False)
    without = fetch()
    assert c.get('/api/runtime').json()['graph_store'].startswith('SQLite')
    for a, b in zip(with_neo, without):
        assert a.get('facts', a.get('edges')) == b.get('facts', b.get('edges'))
        assert a.get('nodes') == b.get('nodes')


def test_remarks_and_aliases_reach_neo4j(web):
    from inteldoc import neo, store
    c = TestClient(web.app)
    with store.connect() as db:
        row = db.execute("SELECT cable,paragraph,subject FROM evidence WHERE classification='S' AND predicate='leads' AND object='org-01' AND subject='p-anzures-y' LIMIT 1").fetchone()
    before = neo.neighborhood_rows('unclassified', ['org-01'], 1, predicates={'leads'})
    assert not [r for r in before if r['subject'] == 'p-anzures-y']
    assert c.post('/api/marks', json={'cable': row['cable'], 'paragraph': row['paragraph'], 'classification': 'U'}).status_code == 200
    after = neo.neighborhood_rows('unclassified', ['org-01'], 1, predicates={'leads'})
    assert [r for r in after if r['subject'] == 'p-anzures-y' and r['controls'] == 'FOUO']
    assert c.delete('/api/marks').status_code == 200
    assert not [r for r in neo.neighborhood_rows('unclassified', ['org-01'], 1, predicates={'leads'}) if r['subject'] == 'p-anzures-y']
    c.post('/api/aliases', json={'entity': 'p-anzures-y', 'alias': 'The Doctor'})
    assert 'The Doctor' in neo.run('MATCH (n:Entity {id: $id}) RETURN n.aliases AS a', id='p-anzures-y')[0]['a']
    c.delete('/api/aliases?entity=p-anzures-y&alias=The%20Doctor')
    assert 'The Doctor' not in neo.run('MATCH (n:Entity {id: $id}) RETURN n.aliases AS a', id='p-anzures-y')[0]['a']


def test_cypher_console_is_read_only(web):
    c = TestClient(web.app)
    r = c.post('/api/cypher', json={'query': "MATCH (p:Person)-[r:LEADS]->(o:Organization {name: 'Bruma del Cobre'}) RETURN DISTINCT p.name AS leader ORDER BY leader"})
    assert r.status_code == 200 and r.json()['columns'] == ['leader'] and ['Yesenia Anzures Ibarra'] in r.json()['rows']
    assert c.post('/api/cypher', json={'query': 'MATCH (n:Entity) RETURN n LIMIT 1'}).json()['rows'][0][0]['labels']
    assert c.post('/api/cypher', json={'query': "CREATE (n:Entity {id: 'x'}) RETURN n"}).status_code == 400
    assert c.post('/api/cypher', json={'query': 'MATCH (n) DETACH DELETE n'}).status_code == 400
    assert c.post('/api/cypher', json={'query': 'MATCH (n) RETURN n LIMIT 1', 'persona': 'unclassified'}).status_code == 403
    assert c.post('/api/cypher', json={'query': 'this is not cypher'}).status_code == 400
    assert c.post('/api/cypher', json={'query': 'MATCH (n:Entity) RETURN count(n) AS n'}).json()['rows'] == [[1253]]
