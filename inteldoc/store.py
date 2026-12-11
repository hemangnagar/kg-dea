import contextvars
import json
import sqlite3
import os
from pathlib import Path
from contextlib import contextmanager
from .world import ROOT

DB = Path(os.getenv('INTELDOC_CORPUS_DIR', str(ROOT/'corpus'))).resolve()/'manifest.sqlite'
SPEND_DB = ROOT/'corpus/manifest.sqlite' if os.getenv('INTELDOC_CORPUS_DIR') else None

# Datasets. The corpus above is the default one, named 'synthetic'. More are listed in INTELDOC_DATASETS as
# name=directory pairs separated by commas; each directory holds its own manifest.sqlite and, when it is not built
# from the world file, a world.json and a dataset.json (label, synthetic, predicate_groups, documents_dir).
DEFAULT = 'synthetic'
_ACTIVE = contextvars.ContextVar('inteldoc_dataset', default=DEFAULT)


def datasets():
    """{name: directory} for every dataset this process serves; the default corpus comes first."""
    out = {DEFAULT: DB.parent}
    for item in os.getenv('INTELDOC_DATASETS', '').split(','):
        name, _, path = item.strip().partition('=')
        if name and path and name != DEFAULT:
            out[name] = Path(path).resolve()
    return out


def dataset():
    """Name of the dataset the current request (or script) is reading."""
    return _ACTIVE.get()


def select(name):
    """Make `name` the dataset for the current context. Returns a token for reset(). KeyError when unknown."""
    if name not in datasets():
        raise KeyError(name)
    return _ACTIVE.set(name)


def reset(token):
    _ACTIVE.reset(token)


def data_root():
    return datasets()[dataset()]


def active_db():
    return DB if dataset() == DEFAULT else data_root()/'manifest.sqlite'


def dataset_info(name=None):
    """What the interface needs to know about a dataset: its label and whether it is made up."""
    name = name or dataset()
    info = {'id': name, 'label': 'Synthetic data (cables and call records)' if name == DEFAULT else name, 'synthetic': name == DEFAULT}
    path = datasets()[name]/'dataset.json'
    if name != DEFAULT and path.exists():
        info.update(json.loads(path.read_text()))
        info['id'] = name
    return info

def use_dataset(path):
    global DB, SPEND_DB
    # Retain one spend ledger across different corpus directories.
    if SPEND_DB is None: SPEND_DB = DB
    DB = Path(path).resolve()/'manifest.sqlite'

@contextmanager
def connect_spend():
    with connect(SPEND_DB or DB) as db:
        yield db

@contextmanager
def connect(path=None):
    path = path or active_db()
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
    CREATE TABLE IF NOT EXISTS cables(id TEXT PRIMARY KEY,state TEXT NOT NULL,record TEXT NOT NULL,error TEXT,attempts INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS evidence(cable TEXT,paragraph INTEGER,subject TEXT,predicate TEXT,object TEXT,date TEXT,until_date TEXT,classification TEXT,controls TEXT,agency TEXT,PRIMARY KEY(cable,paragraph,subject,predicate,object,date,until_date));
    CREATE TABLE IF NOT EXISTS spend(id INTEGER PRIMARY KEY,provider TEXT,operation TEXT,reserved REAL,actual REAL,input_tokens INTEGER,output_tokens INTEGER,status TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,provider TEXT,status TEXT);
    CREATE TABLE IF NOT EXISTS stages(cable TEXT,stage TEXT,payload TEXT,PRIMARY KEY(cable,stage));
    CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS cdr(record_id TEXT PRIMARY KEY,provider TEXT,call_start TEXT,duration_seconds INTEGER,caller_label TEXT,callee_label TEXT,call_type TEXT,caller_person TEXT,callee_person TEXT,caller_window TEXT,callee_window TEXT,handling TEXT);
    CREATE INDEX IF NOT EXISTS cdr_parties ON cdr(caller_person,callee_person,call_start);
    CREATE TABLE IF NOT EXISTS alias_overrides(entity TEXT,alias TEXT,added_by TEXT,added_at TEXT,PRIMARY KEY(entity,alias));
    CREATE TABLE IF NOT EXISTS mark_overrides(cable TEXT,paragraph INTEGER,classification TEXT,controls TEXT,original_classification TEXT,original_controls TEXT,PRIMARY KEY(cable,paragraph));
    CREATE TABLE IF NOT EXISTS evidence_extra(rid INTEGER PRIMARY KEY,quote TEXT,n INTEGER);
    CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,date TEXT,subject TEXT,sender TEXT,recipients TEXT,cc TEXT,agency TEXT,folder TEXT,path TEXT);
    CREATE TABLE IF NOT EXISTS flags(document TEXT,flag TEXT,quote TEXT);
    CREATE INDEX IF NOT EXISTS flags_document ON flags(document);
    ''')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
