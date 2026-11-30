"""Telephone-attribution reporting: the cables that let call records be tied to people.

A call detail record carries two numbers, a time and a duration. It does not say who was holding either handset.
An analyst learns that from reporting: a source names the number someone uses, a handset is recovered at an arrest,
toll analysis ties a number to a subscriber. This module plans that reporting as supplemental cables, a few per
organization per period, each stating which person was using which number on the day the information was obtained.

The plan is deterministic from the world and deliberately incomplete: about three quarters of handsets are ever
reported, a new holder is reported some weeks or months after a handover, and nothing is reported about numbers
outside the world. The cables are written by the same pipeline as the rest of the corpus (Claude Haiku from planted
anchor sentences, or the offline drafter), pass the same checker, and are flagged `supplement='attribution'` so the
main extraction scorecard does not count them.
"""
import json
import random
from datetime import date, timedelta
from .models import Cable, Fact, Paragraph
from .store import connect
from .world import ROOT, load_world

SUPPLEMENT = 'attribution'
FIRST_NUMBER = 5001
AGENCIES = ['FBI', 'DEA', 'HSI']
KINDS = [
    ('Toll analysis', 'Reporting from analysis of telephone toll records obtained under legal process: subscriber checks and the pattern of contacts associate each listed number with the named user as of the date shown.'),
    ('Source reporting', 'A source with access to members of the group identified the telephone number each named person was using as of the date shown; the source had dialed or seen the numbers and did not know how long they had been in use.'),
    ('Device exploitation', 'Handsets and contact lists examined after enforcement activity showed which number each named person was using as of the date shown; the examination did not establish when the numbers were first acquired.'),
]
ARCHIVE = ROOT / 'artifacts/attribution-cables.jsonl'


def phones(world):
    return [e for e in world['entities'] if e['kind'] == 'identifier' and 'TEL' in e['name']]


def plan(world=None, seed=42, period_days=200, per_cable=3, reported_share=0.78, min_lag=25, max_lag=200):
    """Supplemental Cable records (unwritten). Each states, for up to `per_cable` people of one organization, the number
    each was using on the collection date. Handsets are reported with a lag after their holder takes them up, and
    `reported_share` of handsets are ever reported at all."""
    world = world or load_world()
    rng = random.Random(seed * 31 + 7)
    people = {e['id']: e for e in world['entities'] if e['kind'] == 'person'}
    orgs = [e for e in world['entities'] if e['kind'] == 'organization']
    sources = {a: [s for s in world['entities'] if s['kind'] == 'source' and s.get('agency') == a] for a in AGENCIES}
    windows = []  # one per (phone, holder): when reporting can first see it, and when it ends
    for ph in sorted(phones(world), key=lambda e: e['id']):
        if rng.random() > reported_share:
            continue  # nobody ever reports this handset: its calls stay number-to-number
        for h in ph['holders']:
            if h['person'] not in people:
                continue
            start, end = date.fromisoformat(h['from']), min(date.fromisoformat(h['to']), date(2026, 12, 31))
            visible = start + timedelta(days=rng.randrange(min_lag, max_lag))
            if visible < end:
                windows.append({'phone': ph['id'], 'person': h['person'], 'org': people[h['person']].get('organization'), 'visible': visible, 'end': end, 'last': None})
    cables, number = [], FIRST_NUMBER
    for org in sorted(orgs, key=lambda e: e['id']):
        mine = [w for w in windows if w['org'] == org['id']]
        if not mine:
            continue
        day = min(w['visible'] for w in mine) + timedelta(days=rng.randrange(0, 40))
        last_day = max(w['end'] for w in mine)
        while day < last_day:
            active = [w for w in mine if w['visible'] <= day < w['end']]
            # Report what has gone longest without a report; never-reported handsets first.
            active.sort(key=lambda w: (w['last'] is not None, w['last'] or date.min, w['phone']))
            chosen = [w for w in active if w['last'] is None or (day - w['last']).days > 400][:per_cable]
            if chosen:
                for w in chosen:
                    w['last'] = day
                agency = AGENCIES[number % len(AGENCIES)]
                kind, description = KINDS[rng.randrange(len(KINDS))]
                source = sources[agency][number % len(sources[agency])]
                facts = [Fact(subject=w['person'], predicate='uses', object=w['phone'], date=day) for w in chosen]
                report = day + timedelta(days=rng.randrange(2, 12))
                paragraphs = [Paragraph(number=1, classification='U', controls=[], facts=[]),
                              Paragraph(number=2, classification='S', controls=['NF'], facts=facts[:2]),
                              Paragraph(number=3, classification='S', controls=['NF'], facts=facts[2:])]
                cables.append(Cable(cable_id=f'{agency}-{number:06}-IIR-{report.year % 100:02}', agency=agency, office=f'{agency} Synthetic Reporting Office',
                                    report_date=report, subject=f'Telephone attribution reporting in {org["place"]}', event_id='', source_id=source['name'],
                                    reliability=source['reliability'], place=org['place'], keywords=['Telephone attribution', kind, org['place']], ntk=[agency],
                                    relevance='core', paragraphs=paragraphs, description=f'{kind}. {description}', supplement=SUPPLEMENT))
                number += 1
            day += timedelta(days=period_days + rng.randrange(-40, 41))
    return cables


def supplemental_ids(db):
    return {r[0] for r in db.execute("SELECT id FROM cables WHERE record LIKE ?", (f'%"supplement":"{SUPPLEMENT}"%',))}


def stage(cables):
    """Insert planned supplemental cables into the manifest so the normal pipeline run writes them. Idempotent."""
    with connect() as db:
        db.executemany('INSERT OR IGNORE INTO cables(id,state,record) VALUES(?,?,?)', [(c.cable_id, 'planned', c.model_dump_json()) for c in cables])
    return len(cables)


def export(path=None):
    """Write the validated supplemental cables and their extracted evidence to one JSONL file for shipping."""
    path = path or ARCHIVE
    with connect() as db:
        ids = sorted(supplemental_ids(db))
        lines = []
        for cid in ids:
            row = db.execute("SELECT record FROM cables WHERE id=? AND state='validated'", (cid,)).fetchone()
            if not row:
                continue
            evidence = [list(r) for r in db.execute('SELECT cable,paragraph,subject,predicate,object,date,until_date,classification,controls,agency FROM evidence WHERE cable=? ORDER BY paragraph,subject,object', (cid,))]
            lines.append(json.dumps({'record': json.loads(row[0]), 'evidence': evidence}, ensure_ascii=False, sort_keys=True))
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {'cables': len(lines), 'path': str(path)}


def install(path=None):
    """Load shipped supplemental cables into this corpus. Idempotent; refuses a cable that fails the checker."""
    from .pipeline import check
    path = path or ARCHIVE
    world = load_world()
    known = {e['id'] for e in world['entities']}
    installed = 0
    with connect() as db:
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            cable = Cable.model_validate(item['record'])
            if cable.supplement != SUPPLEMENT:
                raise ValueError('Not a supplemental attribution cable: ' + cable.cable_id)
            check(cable, world)
            for row in item['evidence']:
                if row[0] != cable.cable_id or row[2] not in known or row[4] not in known:
                    raise ValueError('Evidence does not belong to ' + cable.cable_id)
            db.execute('INSERT OR REPLACE INTO cables(id,state,record,error,attempts) VALUES(?,?,?,NULL,1)', (cable.cable_id, 'validated', cable.model_dump_json()))
            db.execute('DELETE FROM evidence WHERE cable=?', (cable.cable_id,))
            db.executemany('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?)', item['evidence'])
            installed += 1
    return {'installed': installed}


def build_offline(world=None):
    """Write the supplemental cables with the offline drafter (tests and offline corpora)."""
    from .pipeline import draft, check, extract
    world = world or load_world()
    done = 0
    with connect() as db:
        for c in plan(world):
            c = draft(c, world)
            check(c, world)
            db.execute('INSERT OR REPLACE INTO cables(id,state,record,error,attempts) VALUES(?,?,?,NULL,1)', (c.cable_id, 'validated', c.model_dump_json()))
            db.execute('DELETE FROM evidence WHERE cable=?', (c.cable_id,))
            for p in c.paragraphs:
                for f in extract(p.text, world):
                    db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?)', (c.cable_id, p.number, f.subject, f.predicate, f.object, str(f.date), str(f.until or ''), p.classification, ','.join(p.controls), c.agency))
            done += 1
    return {'built': done}
