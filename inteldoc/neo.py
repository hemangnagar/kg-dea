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
_STATE = {'driver': None, 'ready': None, 'checked': 0.0, 'info': None}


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
    records, _, _ = driver().execute_query(query, params, database_='neo4j')
    return [r.data() for r in records]


def corpus_signature():
    """Identifies the corpus a loaded graph came from: the dataset path plus its evidence count."""
    from . import store
    with store.connect() as db:
        n = db.execute('SELECT count(*) FROM evidence').fetchone()[0]
    return f'v4:{store.DB}:{n}'


def ready():
    """True when Neo4j is enabled, reachable and holds this corpus. Re-checked every 20 s (5 s after a failure)."""
    if not enabled() or _STATE.get('disabled'):
        return False
    now = time.monotonic()
    if _STATE['ready'] is not None and now - _STATE['checked'] < (20 if _STATE['ready'] else 5):
        return _STATE['ready']
    try:
        meta = run('MATCH (m:Meta) RETURN m.signature AS signature, m.relationships AS relationships, m.nodes AS nodes LIMIT 1')
        ok = bool(meta) and meta[0]['signature'] == corpus_signature()
        if ok and _STATE['info'] is None:
            v = run('CALL dbms.components() YIELD name, versions, edition RETURN versions[0] AS version, edition')[0]
            _STATE['info'] = {'version': v['version'], 'edition': v['edition'], 'nodes': meta[0]['nodes'], 'relationships': meta[0]['relationships']}
        if not ok and _STATE['ready'] is not False:
            log.warning('neo4j: reachable but not loaded with this corpus; using the in-memory edge list')
    except Exception as e:
        if _STATE['ready'] is not False:
            log.warning('neo4j: unavailable (%s: %s); using the in-memory edge list', type(e).__name__, str(e)[:160])
        ok = False
    _STATE['ready'], _STATE['checked'] = ok, now
    return ok


def info():
    return _STATE['info'] if ready() else None


def reset_state():
    _STATE.update(ready=None, checked=0.0, info=None, disabled=False)


def disable():
    """Stop using Neo4j in this process (its marks or aliases may be stale) until the service restarts or reloads."""
    _STATE.update(ready=False, disabled=True)


def load(world_entities, domain, rows, overrides, added_aliases, batch=2000):
    """Replace the graph with this corpus. rows are published evidence rows; overrides {(cable, paragraph): (class, controls)}."""
    from .marking import label
    d = driver()
    with d.session(database='neo4j') as s:
        s.run('MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS').consume()
        s.run('CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE').consume()
        s.run('CREATE INDEX entity_name IF NOT EXISTS FOR (n:Entity) ON (n.name)').consume()
        by_id = {e['id']: e for e in world_entities}
        nodes = [{'id': e['id'], 'name': e['name'], 'kind': e['kind'], 'place': e.get('place') or '',
                  'aliases': list(e.get('aliases') or []) + [a for a in added_aliases.get(e['id'], []) if a not in (e.get('aliases') or [])],
                  'domain': domain.get(e['id']) or '', 'domain_name': by_id[domain[e['id']]]['name'] if domain.get(e['id']) else ''} for e in world_entities]
        for kind in sorted({n['kind'] for n in nodes}):
            chunk = [n for n in nodes if n['kind'] == kind]
            s.run(f'UNWIND $rows AS x CREATE (n:Entity:{kind.capitalize()}) SET n = x', rows=chunk).consume()
        for predicate in sorted({r['predicate'] for r in rows}):
            rel = predicate.upper()
            chunk = [{'s': r['subject'], 'o': r['object'], 'p': {'rid': r['rid'], 'predicate': predicate, 'cable': r['cable'], 'paragraph': r['paragraph'], 'date': r['date'],
                      'until_date': r['until_date'] or '', 'classification': r['classification'], 'controls': r['controls'] or '', 'agency': r['agency'],
                      'mark': label(r['classification'], r['controls']), 'pub_mark': label(r['classification'], r['controls']), 'pub_classification': r['classification'], 'pub_controls': r['controls'] or '', 'remarked': False}} for r in rows if r['predicate'] == predicate]
            for i in range(0, len(chunk), batch):
                s.run(f'UNWIND $rows AS x MATCH (a:Entity {{id: x.s}}), (b:Entity {{id: x.o}}) CREATE (a)-[r:{rel}]->(b) SET r = x.p', rows=chunk[i:i + batch]).consume()
        counts = s.run('MATCH (n:Entity) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS relationships').single()
        s.run('CREATE (m:Meta {signature: $sig, nodes: $n, relationships: $r, loaded_at: datetime()})', sig=corpus_signature(), n=counts['nodes'], r=counts['relationships']).consume()
    reset_state()
    apply_marks(overrides)
    return {'nodes': counts['nodes'], 'relationships': counts['relationships']}


def apply_marks(overrides):
    """Make the relationships' effective marks match the current override set."""
    from .marking import label
    run('MATCH ()-[r]->() WHERE r.remarked SET r.classification = r.pub_classification, r.controls = r.pub_controls, r.mark = r.pub_mark, r.remarked = false')
    items = [{'cable': c, 'paragraph': p, 'classification': v[0], 'controls': v[1] or '', 'mark': label(v[0], v[1])} for (c, p), v in overrides.items()]
    if items:
        run('UNWIND $items AS o MATCH ()-[r]->() WHERE r.cable = o.cable AND r.paragraph = o.paragraph '
            'SET r.classification = o.classification, r.controls = o.controls, r.mark = o.mark, r.remarked = true', items=items)


def set_aliases(entity, names):
    run('MATCH (n:Entity {id: $id}) SET n.aliases = $names', id=entity, names=list(names))


def _filter(persona, predicates, agencies, lo, hi, kinds):
    clauses, params = [], {}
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
    with driver().session(database='neo4j', default_access_mode='READ') as s:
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

    with driver().session(database='neo4j', default_access_mode='READ') as s:
        keys, rows, more = s.execute_read(work)
    return {'columns': keys, 'rows': rows, 'truncated': more}
