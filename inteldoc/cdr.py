"""Synthetic call detail records from a partner agency, generated from the world and ingested as a second evidence source.

In the world, people hold handsets over dated windows and about a third of handsets change hands. Calls are sampled
around the world's events and among members of the same organization using whichever handset each person held that
day, so every record has a known true caller and callee, kept in a truth file for scoring.

A call record itself says nothing about who was on the line: two numbers, a time, a duration. Ingestion therefore
attributes a number to a person only from cable reporting (`uses` statements: a source naming someone's number, a
handset recovered at an arrest, toll analysis), never from the world's holder table. Where reporting is silent the
call stays a call between numbers. The scorecard reports how much could be attributed and how often it was right.

Labels are deliberately non-dialable. No cell-site or location data is generated.
"""
import csv
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from .world import ROOT, load_world
from .store import connect, data_root

PROVIDER = 'FBI'
HANDLING = ('U', 'LES')  # classification, dissemination control
NOISE_PREFIX = 'DEMO-TEL-9'  # labels outside the world: unresolvable on purpose


def cdr_dir():
    return data_root() / 'cdr'


def holder_at(identifier, when):
    for h in identifier['holders']:
        if h['from'] <= when < h['to']:
            return h['person']
    return None


def generate(seed=42, count=14000, world=None, out=None):
    """Write <out>/fbi-cdr.csv (what the partner agency hands over) and <out>/fbi-cdr-truth.json (who really spoke)."""
    world = world or load_world()
    rng = random.Random(seed * 7 + 1)
    by_id = {e['id']: e for e in world['entities']}
    phones = [e for e in world['entities'] if e['kind'] == 'identifier' and 'TEL' in e['name']]
    people = [e for e in world['entities'] if e['kind'] == 'person']
    held = {}  # person -> phones
    for ph in phones:
        for h in ph['holders']:
            held.setdefault(h['person'], []).append(ph)

    def label_for(person_id, when):
        """The label this person held on that day; None if they held none, in which case no call is generated."""
        options = [ph for ph in held.get(person_id, []) if holder_at(ph, when) == person_id]
        return rng.choice(options)['name'] if options else None

    def alive(p, when):
        if p.get('death_date') and when > str(p['death_date']):
            return False
        if p.get('arrest_date') and when > str(p['arrest_date']):
            return bool(p.get('release_date')) and when >= str(p['release_date'])
        return True

    def member_at(p, org, when):
        return any(m['organization'] == org and m['from'] <= when < m['to'] for m in p.get('membership', []))

    records, truth = [], {}

    def add(day, a, b, kind):
        when = str(day)
        la, lb = label_for(a, when), label_for(b, when)
        if not la or not lb or la == lb:
            return
        start = datetime.combine(day, datetime.min.time()) + timedelta(seconds=rng.randrange(6 * 3600, 23 * 3600))
        rid = f'{len(records) + 1:06d}'
        records.append({'record_id': rid, 'provider': PROVIDER, 'handling': '//'.join(HANDLING), 'call_start': start.isoformat(timespec='seconds'),
                        'duration_seconds': rng.choice([20, 45, 70, 110, 180, 260, 400, 600, 900]), 'caller_label': la, 'callee_label': lb, 'call_type': kind})
        truth[rid] = {'caller': a, 'callee': b}

    # 1. Calls around events: the main participant speaks with the other participants in the week before and the day after.
    for e in world['events']:
        day = date.fromisoformat(e['date'])
        others = [p['id'] for p in e.get('participants', []) if p['id'].startswith(('p-', 'person-')) and p['id'] != e['person']]
        crew = [p['id'] for p in people if member_at(p, e['org'], e['date']) and alive(p, e['date']) and p['id'] != e['person']]
        others += rng.sample(crew, min(len(crew), 3))
        leader = next((f['subject'] for f in world['leadership'] if f['object'] == e['org'] and f['date'] <= e['date'] < f['until']), None)
        if leader and leader != e['person'] and rng.random() < 0.8:
            others.append(leader)  # the boss is in the loop around most events
        for other in dict.fromkeys(others):
            for _ in range(rng.randint(2, 5)):
                when = day + timedelta(days=rng.randint(-7, 1))
                a, b = (e['person'], other) if rng.random() < 0.6 else (other, e['person'])
                add(when, a, b, 'event-related')
    # 2. Handover coverage: every shared number gets calls on both sides of the change of hands.
    for ph in phones:
        if len(ph['holders']) > 1:
            for h in ph['holders']:
                lo, hi = date.fromisoformat(h['from']), date.fromisoformat(min(h['to'], '2026-10-31'))
                if hi <= lo:
                    continue
                holder = by_id[h['person']]
                crew = [p['id'] for p in people if p['organization'] == holder['organization'] and p['id'] != holder['id']]
                for _ in range(3):
                    when = lo + timedelta(days=rng.randrange((hi - lo).days))
                    other = rng.choice(crew)
                    add(when, holder['id'], other, 'routine') if rng.random() < 0.5 else add(when, other, holder['id'], 'routine')
    # 2b. Stale use: for a share of handed-over phones the previous holder keeps using the number for a few weeks.
    for ph in phones:
        for prev, nxt in zip(ph['holders'], ph['holders'][1:]):
            if rng.random() < 0.5:
                continue
            holder = by_id[prev['person']]
            crew = [p['id'] for p in people if p['organization'] == holder['organization'] and p['id'] != holder['id']]
            for _ in range(rng.randint(1, 3)):
                when = date.fromisoformat(nxt['from']) + timedelta(days=rng.randrange(1, 30))
                other = rng.choice(crew)
                lb = label_for(other, str(when))
                if not lb or lb == ph['name']:
                    continue
                begin = datetime.combine(when, datetime.min.time()) + timedelta(seconds=rng.randrange(6 * 3600, 23 * 3600))
                rid = f'{len(records) + 1:06d}'
                records.append({'record_id': rid, 'provider': PROVIDER, 'handling': '//'.join(HANDLING), 'call_start': begin.isoformat(timespec='seconds'),
                                'duration_seconds': rng.choice([20, 45, 70, 110]), 'caller_label': ph['name'], 'callee_label': lb, 'call_type': 'routine'})
                truth[rid] = {'caller': holder['id'], 'callee': other}
    # 3. Routine calls among members of the same organization.
    start, end = date(2010, 3, 14), date(2026, 10, 31)
    attempts = 0
    while len(records) < count - count // 7 and attempts < count * 20:
        attempts += 1
        when = start + timedelta(days=rng.randrange((end - start).days))
        a = rng.choice(people)
        if not alive(a, str(when)) or not label_for(a['id'], str(when)):
            continue
        crew = [p for p in people if p['id'] != a['id'] and member_at(p, a['organization'], str(when)) and alive(p, str(when))]
        if not crew:
            continue
        add(when, a['id'], rng.choice(crew)['id'], 'routine')
    # 4. Noise: calls to and from labels the world does not know (wrong numbers, unrelated subscribers).
    attempts = 0
    while len(records) < count and attempts < count * 20:
        attempts += 1
        when = start + timedelta(days=rng.randrange((end - start).days))
        a = rng.choice(people)
        la = label_for(a['id'], str(when))
        if not la:
            continue
        unknown = f'{NOISE_PREFIX}{rng.randrange(10000, 99999)}'
        rid = f'{len(records) + 1:06d}'
        caller, callee = (la, unknown) if rng.random() < 0.5 else (unknown, la)
        begin = datetime.combine(when, datetime.min.time()) + timedelta(seconds=rng.randrange(6 * 3600, 23 * 3600))
        records.append({'record_id': rid, 'provider': PROVIDER, 'handling': '//'.join(HANDLING), 'call_start': begin.isoformat(timespec='seconds'),
                        'duration_seconds': rng.choice([5, 12, 30, 60]), 'caller_label': caller, 'callee_label': callee, 'call_type': 'unrelated'})
        truth[rid] = {'caller': a['id'] if caller == la else None, 'callee': a['id'] if callee == la else None}
    records.sort(key=lambda r: r['call_start'])
    out = Path(out) if out else cdr_dir()
    out.mkdir(parents=True, exist_ok=True)
    with open(out / 'fbi-cdr.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['record_id', 'provider', 'handling', 'call_start', 'duration_seconds', 'caller_label', 'callee_label', 'call_type'])
        w.writeheader(); w.writerows(records)
    (out / 'fbi-cdr-truth.json').write_text(json.dumps(truth, indent=0))
    return {'records': len(records), 'path': str(out / 'fbi-cdr.csv')}


ATTRIBUTION_AFTER_DAYS = 730   # a report keeps attributing a number for two years after it was made
ATTRIBUTION_BEFORE_DAYS = 90   # and reaches back three months before it, never further


def reports(db, world):
    """What the reporting says about who uses which number: {label: [(date, person, cable, paragraph), ...]} sorted by date.
    Built only from `uses` statements extracted from cables. The world's holder table is never consulted."""
    names = {e['id']: e['name'] for e in world['entities'] if e['kind'] == 'identifier' and 'TEL' in e['name']}
    people = {e['id'] for e in world['entities'] if e['kind'] == 'person'}
    out = {}
    for r in db.execute("SELECT subject,object,date,cable,paragraph FROM evidence WHERE predicate='uses' ORDER BY date,cable,paragraph"):
        if r['object'] in names and r['subject'] in people:
            out.setdefault(names[r['object']], []).append((r['date'], r['subject'], r['cable'], r['paragraph']))
    return out


def resolve(label, day, reported):
    """Number -> (person, basis) from reporting alone. The most recent report at or before the call decides, if it is
    no more than two years old; failing that, a report made within three months after the call. Otherwise nobody."""
    known = reported.get(label)
    if not known:
        return None, None
    when = date.fromisoformat(day)
    before = [r for r in known if r[0] <= day]
    if before:
        r = before[-1]; gap = (when - date.fromisoformat(r[0])).days
        if gap <= ATTRIBUTION_AFTER_DAYS:
            return r[1], {'person': r[1], 'cable': r[2], 'paragraph': r[3], 'reported': r[0], 'gap_days': gap, 'direction': 'before the call'}
    after = [r for r in known if r[0] > day]
    if after:
        r = after[0]; gap = (date.fromisoformat(r[0]) - when).days
        if gap <= ATTRIBUTION_BEFORE_DAYS:
            return r[1], {'person': r[1], 'cable': r[2], 'paragraph': r[3], 'reported': r[0], 'gap_days': gap, 'direction': 'after the call'}
    return None, None


def ingest(path=None, world=None):
    """Load the partner CSV, attribute each number from cable reporting, store the records, and write `called` edges.
    A party nobody has reported on stays a number: the edge then runs to the phone itself, not to a person.
    Numbers outside the world's identifiers are kept in the record table only."""
    world = world or load_world()
    path = Path(path) if path else cdr_dir() / 'fbi-cdr.csv'
    phone_ids = {e['name']: e['id'] for e in world['entities'] if e['kind'] == 'identifier'}
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    with connect() as db:
        reported = reports(db, world)
        db.execute("DELETE FROM evidence WHERE cable LIKE 'FBI-CDR-%'")
        db.execute('DELETE FROM cdr')
        both = edges = 0
        for r in rows:
            day = r['call_start'][:10]
            caller, cw = resolve(r['caller_label'], day, reported)
            callee, ew = resolve(r['callee_label'], day, reported)
            classification, controls = r['handling'].split('//', 1) if '//' in r['handling'] else (r['handling'], '')
            db.execute('INSERT INTO cdr VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (r['record_id'], r['provider'], r['call_start'], int(r['duration_seconds']), r['caller_label'], r['callee_label'], r['call_type'],
                        caller, callee, json.dumps(cw) if cw else None, json.dumps(ew) if ew else None, r['handling']))
            both += bool(caller and callee)
            a, b = caller or phone_ids.get(r['caller_label']), callee or phone_ids.get(r['callee_label'])
            if a and b and a != b:
                edges += 1
                db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?)',
                           (f"FBI-CDR-{r['record_id']}", 0, a, 'called', b, day, '', classification, controls, r['provider']))
    return {'records': len(rows), 'both_parties_attributed': both, 'call_edges_written': edges, 'numbers_with_reporting': len(reported)}


def score():
    """How much of the call data reporting could attribute, and how often that attribution was right, against the
    generator's truth (who really placed each call), which the resolver never sees."""
    truth_path = cdr_dir() / 'fbi-cdr-truth.json'
    if not truth_path.exists():
        return None
    truth = json.loads(truth_path.read_text())
    world = load_world()
    phones = {e['name']: e for e in world['entities'] if e['kind'] == 'identifier' and 'TEL' in e['name']}
    with connect() as db:
        rows = db.execute('SELECT record_id,call_start,caller_label,callee_label,caller_person,callee_person FROM cdr').fetchall()
        reported = reports(db, world)
        from .attribution import supplemental_ids
        supplemental = supplemental_ids(db)
        statements = db.execute("SELECT DISTINCT subject,object,date,cable FROM evidence WHERE predicate='uses'").fetchall()
    if not rows:
        return None
    ids = {e['id']: name for name, e in phones.items()}
    phone_statements = [s for s in statements if s['object'] in ids]
    consistent = sum(1 for s in phone_statements if holder_at(phones[ids[s['object']]], s['date']) == s['subject'])
    total = both = one = neither = unknown_number = parties = attributed = correct = stale = 0
    seen = set()
    for rid, start, la, lb, pa, pb in rows:
        t = truth.get(rid)
        if t is None:
            continue
        total += 1
        unknown_number += (la not in phones or lb not in phones)
        both += bool(pa and pb); one += bool(pa) != bool(pb); neither += not pa and not pb
        for label, got, true in ((la, pa, t['caller']), (lb, pb, t['callee'])):
            if label not in phones:
                continue
            seen.add(label); parties += 1
            if got:
                attributed += 1
                if got == true:
                    correct += 1
                elif any(h['person'] == got for h in phones[label]['holders']):
                    stale += 1  # reported for someone who did hold this number, at another time
    naive = lambda label: reported[label][0][1] if label in reported else None  # first person ever reported, forever
    naive_right = naive_made = 0
    for rid, start, la, lb, pa, pb in rows:
        t = truth.get(rid)
        if t is None:
            continue
        for label, true in ((la, t['caller']), (lb, t['callee'])):
            if label in phones and naive(label):
                naive_made += 1; naive_right += naive(label) == true
    return {'provider': PROVIDER, 'handling': '//'.join(HANDLING), 'records': total, 'records_with_unknown_number': unknown_number,
            'records_both_attributed': both, 'records_one_attributed': one, 'records_unattributed': neither,
            'numbers_seen': len(seen), 'numbers_with_reporting': len([l for l in seen if l in reported]),
            'parties': parties, 'parties_attributed': attributed, 'attribution_accuracy': correct / attributed if attributed else 0,
            'wrong_attributions': attributed - correct, 'wrong_because_number_changed_hands': stale,
            'naive_first_report_accuracy': naive_right / naive_made if naive_made else 0,
            'attribution_statements': len(phone_statements), 'attribution_statements_true': consistent,
            'attribution_cables': len(supplemental), 'after_days': ATTRIBUTION_AFTER_DAYS, 'before_days': ATTRIBUTION_BEFORE_DAYS,
            'call_edges': db_count(),
            'method': 'A number is tied to a person only when a cable reports that person using it: the most recent report at or before the call, if no more than two years old, otherwise a report made within three months after it. Call records themselves carry no names. Unreported numbers stay numbers.'}


def db_count():
    with connect() as db:
        return db.execute("SELECT count(DISTINCT subject||predicate||object||date) FROM evidence WHERE predicate='called'").fetchone()[0]


def corroboration(people, event_date, window_before=7, window_after=1):
    """Calls between the given people within a window around an event date: the fusion the demo shows."""
    people = sorted(set(people))
    if len(people) < 2:
        return []
    lo = str(date.fromisoformat(event_date) - timedelta(days=window_before)); hi = str(date.fromisoformat(event_date) + timedelta(days=window_after))
    out = []
    with connect() as db:
        for i, a in enumerate(people):
            for b in people[i + 1:]:
                calls = db.execute("SELECT record_id,call_start,duration_seconds,caller_person FROM cdr WHERE ((caller_person=? AND callee_person=?) OR (caller_person=? AND callee_person=?)) AND substr(call_start,1,10) BETWEEN ? AND ? ORDER BY call_start",
                                   (a, b, b, a, lo, hi)).fetchall()
                if calls:
                    out.append({'a': a, 'b': b, 'count': len(calls), 'from': lo, 'to': hi,
                                'records': [{'record_id': c[0], 'call_start': c[1], 'duration_seconds': c[2], 'caller': c[3]} for c in calls[:5]]})
    return out
