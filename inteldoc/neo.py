"""Neo4j as the graph store.

Optional: enabled when INTELDOC_NEO4J_URI is set (the deploy kit writes it to /etc/inteldoc.env). The graph is loaded
from the same evidence the rest of the system uses, so SQLite stays the system of record for cables, marks and
aliases, and Neo4j serves the traversals: the explorer, entity neighborhoods and question retrieval. When the
variable is unset, or the server is unreachable or holds a different corpus, callers fall back to the in-memory
edge list and say so.

Model: (:Entity:<Kind> {id, name, kind, place, aliases, domain, domain_name}) nodes, and one relationship per
evidence row, typed by the predicate in upper case, carrying its provenance: rid (the SQLite rowid), cable, paragraph,
date, until_date, classification, controls, agency. Traversals return rids; the app maps them to its cached rows. Runtime re-marks rewrite the access tier and its display mark on the affected relationships
(the published values are kept in pub_classification/pub_controls/pub_mark); analyst aliases rewrite the node's alias list.
"""
import logging
import os
import threading
import time

log = logging.getLogger('inteldoc')
_LOCK = threading.Lock()
_STATE = {'driver': None}
_STATES = {}


def _state():
    """Readiness is tracked per dataset: one may be loaded in Neo4j while another is not."""
    from . import store
    return _STATES.setdefault(store.dataset(), {'ready': None, 'checked': 0.0, 'info': None})


def database():
    """The Neo4j database this dataset lives in. Community has one; with Enterprise or Aura a dataset can name its
    own in dataset.json (neo4j_database). Datasets sharing a database are kept apart by their dataset property."""
    from . import store
    return store.dataset_info().get('neo4j_database') or os.environ.get('INTELDOC_NEO4J_DATABASE', 'neo4j')


def _dataset():
    from . import store
    return store.dataset()


def enabled():
    return bool(os.environ.get('INTELDOC_NEO4J_URI'))


def driver():
    with _LOCK:
        if _STATE['driver'] is None:
            from neo4j import GraphDatabase
            _STATE['driver'] = GraphDatabase.driver(os.environ['INTELDOC_NEO4J_URI'],
                                                    auth=(os.environ.get('INTELDOC_NEO4J_USER', 'neo4j'), os.environ.get('INTELDOC_NEO4J_PASSWORD', '')),
                                                    connection_timeout=3, max_transaction_retry_time=3)
        return _STATE['driver']


def run(query, **params):
    records, _, _ = driver().execute_query(query, params, database_=database())
    return [r.data() for r in records]


def corpus_signature():
    """Identifies the corpus a loaded graph came from: the dataset path plus its evidence count."""
    from . import store
    with store.connect() as db:
        n = db.execute('SELECT count(*) FROM evidence').fetchone()[0]
    return f'v5:{store.dataset()}:{store.active_db()}:{n}'


def ready():
    """True when Neo4j is enabled, reachable and holds this corpus. Re-checked every 20 s (5 s after a failure)."""
    st = _state()
    if not enabled() or st.get('disabled'):
        return False
    now = time.monotonic()
    if st['ready'] is not None and now - st['checked'] < (20 if st['ready'] else 5):
        return st['ready']
    try:
        meta = run('MATCH (m:Meta {dataset: $dataset}) RETURN m.signature AS signature, m.relationships AS relationships, m.nodes AS nodes LIMIT 1', dataset=_dataset())
        ok = bool(meta) and meta[0]['signature'] == corpus_signature()
        if ok and st['info'] is None:
            v = run('CALL dbms.components() YIELD name, versions, edition RETURN versions[0] AS version, edition')[0]
            st['info'] = {'version': v['version'], 'edition': v['edition'], 'nodes': meta[0]['nodes'], 'relationships': meta[0]['relationships']}
        if not ok and st['ready'] is not False:
            log.warning('neo4j: reachable but not loaded with the %s dataset; using the in-memory edge list', _dataset())
    except Exception as e:
        if st['ready'] is not False:
            log.warning('neo4j: unavailable (%s: %s); using the in-memory edge list', type(e).__name__, str(e)[:160])
        ok = False
    st['ready'], st['checked'] = ok, now
    return ok


def info():
    return _state()['info'] if ready() else None


def reset_state():
    _state().update(ready=None, checked=0.0, info=None, disabled=False)


def disable():
    """Stop using Neo4j in this process (its marks or aliases may be stale) until the service restarts or reloads."""
    _state().update(ready=False, disabled=True)


def load(world_entities, domain, rows, overrides, added_aliases, batch=2000):
    """Replace this dataset's part of the graph. rows are published evidence rows; overrides {(cable, paragraph): (class, controls)}.
    Other datasets' nodes are left alone. Nodes from before datasets were tagged are removed with the default dataset."""
    from .marking import label
    from . import store
    d = driver(); name = _dataset()
    with d.session(database=database()) as s:
        old = '(x.dataset = $dataset OR x.dataset IS NULL)' if name == store.DEFAULT else 'x.dataset = $dataset'
        # Relationships first, then nodes: one DETACH DELETE over a well-connected graph does not fit a 1 GB heap.
        s.run(f'MATCH ()-[x]->() WHERE {old} CALL (x) {{ DELETE x }} IN TRANSACTIONS OF 5000 ROWS', dataset=name).consume()
        s.run(f'MATCH (x) WHERE {old} CALL (x) {{ DETACH DELETE x }} IN TRANSACTIONS OF 5000 ROWS', dataset=name).consume()
        s.run('CREATE INDEX entity_dataset IF NOT EXISTS FOR (n:Entity) ON (n.dataset)').consume()
        s.run('CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE').consume()
        s.run('CREATE INDEX entity_name IF NOT EXISTS FOR (n:Entity) ON (n.name)').consume()
        by_id = {e['id']: e for e in world_entities}
        nodes = [{'dataset': name, 'id': e['id'], 'name': e['name'], 'kind': e['kind'], 'place': e.get('place') or '',
                  'aliases': list(e.get('aliases') or []) + [a for a in added_aliases.get(e['id'], []) if a not in (e.get('aliases') or [])],
                  'domain': domain.get(e['id']) or '', 'domain_name': by_id[domain[e['id']]]['name'] if domain.get(e['id']) else ''} for e in world_entities]
        for kind in sorted({n['kind'] for n in nodes}):
            chunk = [n for n in nodes if n['kind'] == kind]
            s.run(f'UNWIND $rows AS x CREATE (n:Entity:{kind.capitalize()}) SET n = x', rows=chunk).consume()
        for predicate in sorted({r['predicate'] for r in rows}):
            rel = predicate.upper()
            chunk = [{'s': r['subject'], 'o': r['object'], 'p': {'dataset': name, 'quote': r.get('quote') or '', 'rid': r['rid'], 'predicate': predicate, 'cable': r['cable'], 'paragraph': r['paragraph'], 'date': r['date'],
                      'until_date': r['until_date'] or '', 'classification': r['classification'], 'controls': r['controls'] or '', 'agency': r['agency'],
                      'mark': label(r['classification'], r['controls']), 'pub_mark': label(r['classification'], r['controls']), 'pub_classification': r['classification'], 'pub_controls': r['controls'] or '', 'remarked': False}} for r in rows if r['predicate'] == predicate]
            for i in range(0, len(chunk), batch):
                s.run(f'UNWIND $rows AS x MATCH (a:Entity {{id: x.s}}), (b:Entity {{id: x.o}}) CREATE (a)-[r:{rel}]->(b) SET r = x.p', rows=chunk[i:i + batch]).consume()
        counts = s.run('MATCH (n:Entity {dataset: $dataset}) WITH count(n) AS nodes OPTIONAL MATCH ()-[r {dataset: $dataset}]->() RETURN nodes, count(r) AS relationships', dataset=name).single()
        s.run('CREATE (m:Meta {dataset: $dataset, signature: $sig, nodes: $n, relationships: $r, loaded_at: datetime()})', dataset=name, sig=corpus_signature(), n=counts['nodes'], r=counts['relationships']).consume()
    reset_state()
    apply_marks(overrides)
    return {'nodes': counts['nodes'], 'relationships': counts['relationships']}


def apply_marks(overrides):
    """Make the relationships' effective marks match the current override set."""
    from .marking import label
    run('MATCH ()-[r {dataset: $dataset}]->() WHERE r.remarked SET r.classification = r.pub_classification, r.controls = r.pub_controls, r.mark = r.pub_mark, r.remarked = false', dataset=_dataset())
    items = [{'cable': c, 'paragraph': p, 'classification': v[0], 'controls': v[1] or '', 'mark': label(v[0], v[1])} for (c, p), v in overrides.items()]
    if items:
        run('UNWIND $items AS o MATCH ()-[r {dataset: $dataset}]->() WHERE r.cable = o.cable AND r.paragraph = o.paragraph '
            'SET r.classification = o.classification, r.controls = o.controls, r.mark = o.mark, r.remarked = true', items=items, dataset=_dataset())


def set_aliases(entity, names):
    run('MATCH (n:Entity {id: $id}) SET n.aliases = $names', id=entity, names=list(names))


def _filter(persona, predicates, agencies, lo, hi, kinds):
    clauses, params = ['r.dataset = $dataset'], {'dataset': _dataset()}
    if persona == 'unclassified':
        clauses.append("r.classification = 'U' AND NOT r.controls CONTAINS 'LES'")
    if predicates:
        clauses.append('r.predicate IN $predicates'); params['predicates'] = sorted(predicates)
    if agencies:
        clauses.append('r.agency IN $agencies'); params['agencies'] = sorted(agencies)
    if lo and hi:
        clauses.append("r.date <= $hi AND ((r.until_date <> '' AND r.until_date > $lo) OR (r.until_date = '' AND r.date >= $lo))")
        params.update(lo=lo, hi=hi)
    if kinds:
        clauses.append('n.kind IN $kinds AND m.kind IN $kinds'); params['kinds'] = sorted(kinds)
    return (' AND ' + ' AND '.join(clauses) if clauses else ''), params


def neighborhood_rids(persona, ids, hops=2, predicates=None, agencies=None, lo=None, hi=None, kinds=None):
    """Ids (SQLite rowids) of the evidence rows within `hops` of `ids`, with the same semantics as the in-memory
    traversal: expand the frontier hops-1 times over the filtered relationships, then take every filtered relationship
    touching what was reached. Neo4j does the traversal and filtering; only integers cross the wire."""
    where, params = _filter(persona, predicates, agencies, lo, hi, kinds)
    reached = set(ids)
    with driver().session(database=database(), default_access_mode='READ') as s:
        for _ in range(max(0, hops - 1)):
            found = s.run(f'MATCH (n:Entity)-[r]-(m:Entity) WHERE n.id IN $reached{where} RETURN collect(DISTINCT m.id) AS ids', reached=sorted(reached), **params).single()['ids']
            reached |= set(found)
        return s.run(f'MATCH (n:Entity)-[r]-(m:Entity) WHERE n.id IN $reached{where} RETURN collect(DISTINCT r.rid) AS rids', reached=sorted(reached), **params).single()['rids']


def _plain(value):
    from neo4j.graph import Node, Relationship, Path
    if isinstance(value, Node):
        return {'node': value.get('name') or value.get('signature') or value.element_id, 'labels': sorted(value.labels), **{k: value[k] for k in ('id', 'kind', 'place', 'domain_name', 'aliases') if k in value}}
    if isinstance(value, Relationship):
        return {'relationship': value.type, 'from': value.start_node.get('name') if value.start_node else None, 'to': value.end_node.get('name') if value.end_node else None,
                **{k: value[k] for k in ('date', 'until_date', 'cable', 'paragraph', 'mark', 'agency') if k in value}}
    if isinstance(value, Path):
        return ' → '.join((n.get('name') or n.element_id) for n in value.nodes)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def console(query, limit=200, timeout=8):
    """Run one read-only Cypher statement and return up to `limit` rows as plain values. Writes are refused by the server."""
    from neo4j import unit_of_work

    @unit_of_work(timeout=timeout)
    def work(tx):
        result = tx.run(query)
        keys = list(result.keys())
        rows, more = [], False
        for record in result:
            if len(rows) >= limit:
                more = True
                break
            rows.append([_plain(record[k]) for k in keys])
        return keys, rows, more

    with driver().session(database=database(), default_access_mode='READ') as s:
        keys, rows, more = s.execute_read(work)
    return {'columns': keys, 'rows': rows, 'truncated': more}
