#!/usr/bin/env python3
"""Build a dataset directory from a graph export (entities, evidence, flags and emails as .jsonl.xz files).

The export is the one kg-platform writes for its Enron pack: entity rows {id, name, kind, aliases, domain},
evidence rows {subject, predicate, object, cable, paragraph, date, until_date, classification, controls, agency,
quote, count}, flag rows {cable, flag, quote} and email rows {cable, date, subject, from, to, cc, agency, folder, path}.
The result is served next to the default corpus by listing it in INTELDOC_DATASETS (name=directory).
"""
import argparse
import json
import lzma
from pathlib import Path

GROUPS = {'structure': ['works_for', 'reports_to'], 'events': ['party_to', 'involved_in', 'instructed', 'met_with'],
          'identifiers': [], 'communications': ['emailed']}


def lines(path):
    if not path.exists():
        return
    with lzma.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            yield json.loads(line)


def text(value):
    return ', '.join(value) if isinstance(value, list) else (value or '')


def build(export, out, name, label, documents_dir=None, questions=()):
    from inteldoc import store
    export, out = Path(export), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / 'manifest.sqlite'
    for suffix in ['', '-wal', '-shm']:
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    entities = []
    for e in lines(export / 'entities.jsonl.xz'):
        item = {'id': e['id'], 'name': e['name'], 'kind': e['kind'], 'place': e.get('place') or '', 'aliases': list(e.get('aliases') or [])}
        if e['kind'] == 'person' and e.get('domain'):
            item['organization'] = e['domain']
        entities.append(item)
    known = {e['id'] for e in entities}
    counts = {'entities': len(entities), 'evidence': 0, 'skipped': 0, 'documents': 0, 'flags': 0}
    with store.connect(db_path) as db:
        for r in lines(export / 'evidence.jsonl.xz'):
            if r['subject'] not in known or r['object'] not in known:
                counts['skipped'] += 1
                continue
            cur = db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?)',
                             (r.get('cable') or '', r.get('paragraph') or 0, r['subject'], r['predicate'], r['object'], r.get('date') or '', r.get('until_date') or '',
                              r.get('classification') or 'U', r.get('controls') or '', r.get('agency') or ''))
            if not cur.rowcount:
                counts['skipped'] += 1
                continue
            counts['evidence'] += 1
            if r.get('quote') or r.get('count'):
                db.execute('INSERT INTO evidence_extra VALUES(?,?,?)', (cur.lastrowid, r.get('quote') or None, r.get('count') or None))
        for d in lines(export / 'emails.jsonl.xz'):
            db.execute('INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?,?,?,?,?)',
                       (d['cable'], d.get('date') or '', d.get('subject') or '', text(d.get('from')), text(d.get('to')), text(d.get('cc')),
                        d.get('agency') or '', d.get('folder') or '', d.get('path') or ''))
            counts['documents'] += 1
        for f in lines(export / 'flags.jsonl.xz'):
            db.execute('INSERT INTO flags VALUES(?,?,?)', (f['cable'], f['flag'], f.get('quote') or ''))
            counts['flags'] += 1
    (out / 'world.json').write_text(json.dumps({'status': 'imported', 'notes': label, 'entities': entities, 'events': []}, ensure_ascii=False))
    info = {'label': label, 'synthetic': False, 'document_noun': 'email', 'predicate_groups': GROUPS}
    if questions:
        info['sample_questions'] = list(questions)
    if documents_dir:
        info['documents_dir'] = str(Path(documents_dir).resolve())
    (out / 'dataset.json').write_text(json.dumps(info, indent=1))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--export', required=True, help='Directory holding entities.jsonl.xz, evidence.jsonl.xz, flags.jsonl.xz and emails.jsonl.xz')
    parser.add_argument('--out', required=True, help='Dataset directory to write (its manifest.sqlite is replaced)')
    parser.add_argument('--name', default='enron')
    parser.add_argument('--label', default='Enron email (real data)')
    parser.add_argument('--documents-dir', help='Directory the email paths are relative to, when the raw files are on this machine')
    parser.add_argument('--question', action='append', default=[], help='A sample question to show as a button; repeat for more')
    args = parser.parse_args()
    counts = build(args.export, args.out, args.name, args.label, args.documents_dir, args.question)
    print(json.dumps(counts))
    print(f'Serve it with INTELDOC_DATASETS={args.name}={Path(args.out).resolve()}')


if __name__ == '__main__':
    main()
