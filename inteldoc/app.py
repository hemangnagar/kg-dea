import json
from pathlib import Path
import re
from functools import lru_cache
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response, PlainTextResponse
from pydantic import BaseModel, Field
from .world import ROOT, load_world
from .store import connect, connect_spend
from . import store
from .models import Cable
from .pipeline import score
from .xmlio import render
from .settings import load_config
from .providers import provider_from_config, BudgetExceeded
from .llm import answer_question
from . import auth, marks, narrate, aliases, neo, marking
import os
import logging
log=logging.getLogger('inteldoc')

app=FastAPI(title='Knowledge Graph / Synthetic intelligence workbench',version='0.1.0')
auth.install(app)
Persona=Literal['secret','unclassified']

class DatasetChoice:
    """Each request reads one dataset: the X-Dataset header, else the dataset query parameter, else the default
    corpus. Everything below reaches the data through store.connect() and world(), which follow this choice."""
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        from urllib.parse import parse_qs
        name=dict(scope.get('headers') or []).get(b'x-dataset',b'').decode('latin-1').strip() or (parse_qs(scope.get('query_string',b'').decode('latin-1')).get('dataset') or [''])[0]
        if not name:return await self.app(scope,receive,send)
        try:token=store.select(name)
        except KeyError:
            await send({'type':'http.response.start','status':404,'headers':[(b'content-type',b'application/json')]})
            return await send({'type':'http.response.body','body':b'{"detail":"No such dataset"}'})
        try:await self.app(scope,receive,send)
        finally:store.reset(token)
app.add_middleware(DatasetChoice)

@lru_cache
def _world(name,root):
    path=Path(root)/'world.json'
    return json.loads(path.read_text()) if name!=store.DEFAULT and path.exists() else load_world()
def world():return _world(store.dataset(),str(store.data_root()))
world.cache_clear=_world.cache_clear
import threading
_CACHES={}; _CACHE_LOCK=threading.Lock()

import time
_VERSIONS={}
def current_version():
    """(dataset path, re-mark version, alias version). Re-read at most every 0.3 s: hot paths call this per row."""
    now=time.monotonic(); v=_VERSIONS.setdefault(store.dataset(),{'at':0.0,'value':None})
    if now-v['at']>0.3 or v['value'] is None or v['value'][0]!=str(store.active_db()):
        v['value']=(str(store.active_db()),marks.version(),aliases.version()); v['at']=now
    return v['value']

def bump_version():
    """Call after writing an override so the next request sees it at once."""
    for v in _VERSIONS.values():v['at']=0.0

def cached(key,make):
    """Per-process memo, one per dataset, keyed on the re-mark version: the evidence table is static at runtime, only the marks move."""
    version=current_version()
    with _CACHE_LOCK:
        cache=_CACHES.setdefault(store.dataset(),{})
        if cache.get('version')!=version:
            cache.clear(); cache['version']=version
        hit=cache.get(key)
    if hit is not None:return hit
    value=make()
    with _CACHE_LOCK:
        if cache.get('version')==version:cache[key]=value
    return value

@lru_cache
def _base_entities(name,root):return {e['id']:e for e in world()['entities']}
def base_entities():return _base_entities(store.dataset(),str(store.data_root()))
base_entities.cache_clear=_base_entities.cache_clear

def large():
    """A dataset too big to draw or scan whole: views take its best-connected part instead."""
    return len(base_entities())>5000

def entities():
    """World entities with analyst-added aliases merged in (cached per alias version)."""
    def make():
        extra=aliases.by_entity()
        if not extra:return base_entities()
        out=dict(base_entities())
        for id,names in extra.items():
            if id in out:out[id]={**out[id],'aliases':list(out[id]['aliases'])+[a for a in names if a not in out[id]['aliases']],'added_aliases':names}
        return out
    return cached(('entities',),make)
entities.cache_clear=lambda:(base_entities.cache_clear(),domain_of.cache_clear(),_CACHES.clear(),bump_version())  # tests switch worlds between fixtures

def domain_of():return _domain_of(store.dataset(),str(store.data_root()))
@lru_cache
def _domain_of(name,root):
    """Entity id -> organization id (the organization's own graph, or 'domain', the entity belongs to). Person: current
    organization; company: its owner's; asset: its operator; event: the organization it was sampled for. Others: none."""
    w=world(); ents=base_entities(); out={}
    for e in w['entities']:
        if e['kind']=='organization':out[e['id']]=e['id']
        elif e['kind']=='person' and e.get('organization'):out[e['id']]=e['organization']
        elif e['kind']=='asset' and e.get('operator'):out[e['id']]=e['operator']
    for e in w['entities']:
        if e['kind']=='company' and e.get('owner') in out:out[e['id']]=out[e['owner']]
    for ev in w['events']:
        if ev.get('org'):out[ev['id']]=ev['org']
    return out
domain_of.cache_clear=_domain_of.cache_clear

def domain_trail(facts):
    """Which organizations' graphs an answer touches, and the facts that cross from one into another."""
    dom=domain_of(); ents=entities()
    touched={}
    for f in facts:
        for k in ('subject','object'):
            d=dom.get(f[k])
            if d:touched[d]=touched.get(d,0)+1
    hops=[]
    for i,f in enumerate(facts):
        a,b=dom.get(f['subject']),dom.get(f['object'])
        if a and b and a!=b:
            hops.append({'fact_index':i,'from':a,'from_name':ents[a]['name'],'to':b,'to_name':ents[b]['name'],'predicate':f['predicate'],
                         'subject':f['subject'],'subject_name':ents[f['subject']]['name'],'object':f['object'],'object_name':ents[f['object']]['name'],'date':f['date'],'count':f['count']})
    domains=[{'id':d,'name':ents[d]['name'],'facts':n} for d,n in sorted(touched.items(),key=lambda x:-x[1])]
    return {'domains':domains,'hops':hops}

def visible(persona):
    """Evidence rows this persona may see. Cached per process; rows are shared, so callers must not mutate them."""
    def make():
        with connect() as db:
            rows=[dict(r) for r in db.execute("SELECT e.*,x.quote,x.n FROM evidence e LEFT JOIN evidence_extra x ON x.rid=e.rowid").fetchall()]
        # Runtime re-marks (demo control) apply before the persona filter, so a downgraded paragraph becomes visible
        # and an upgraded one disappears for the Unclassified persona. Both demo personas share agency NTK profiles;
        # partner data under LES handling is modelled as unavailable to the Unclassified // FOUO demo persona.
        rows=marks.apply(rows)
        if persona=='unclassified':
            rows=[r for r in rows if r['classification']=='U' and 'LES' not in (r['controls'] or '')]
        return rows
    return cached(('visible',persona),make)

def allowed_ids(persona):
    return cached(('allowed',persona),lambda:frozenset(r[k] for r in visible(persona) for k in ['subject','object']))

def public_entity(id):
    e=entities()[id]; d=domain_of().get(id)
    return {**e,'domain':d,'domain_name':entities()[d]['name'] if d else None}

def neighborhood(rows,ids,hops=2):
    reached=set(ids); selected=[]
    for _ in range(hops):
        nxt=[r for r in rows if r['subject'] in reached or r['object'] in reached]
        selected=nxt; reached|={r[k] for r in nxt for k in ['subject','object']}
    return selected

def rows_by_rid():
    """Evidence rows keyed by SQLite rowid, with runtime re-marks applied (cached per override version)."""
    def make():
        with connect() as db:
            raw=[dict(r) for r in db.execute("SELECT e.rowid AS rid,e.*,x.quote,x.n FROM evidence e LEFT JOIN evidence_extra x ON x.rid=e.rowid").fetchall()]
        rids=[r.pop('rid') for r in raw]
        return dict(zip(rids,marks.apply(raw)))
    return cached(('byrid',),make)

def graph_rows(persona,ids,hops,rows=None,**filters):
    """Rows within `hops` of `ids`: traversed in Neo4j when it is the graph store, else in the in-memory edge list.
    `rows` is the already-filtered in-memory candidate set used for the fallback."""
    if neo.ready():
        try:
            table=rows_by_rid(); found=[table[i] for i in neo.neighborhood_rids(persona,ids,hops,**filters)]
            # The persona filter ran in Cypher; repeat it on the app's own rows so access never rests on one store.
            return [r for r in found if r['classification']=='U' and 'LES' not in (r['controls'] or '')] if persona=='unclassified' else found
        except Exception as e:
            log.warning('neo4j: traversal failed (%s: %s); using the in-memory edge list',type(e).__name__,str(e)[:160]); neo.reset_state()
    return neighborhood(rows if rows is not None else visible(persona),ids,hops)

def compact(rows,limit=60,merge=False,by_count=False):
    """Rows grouped into facts, newest first. With `merge` the same relationship said on many dates is one fact,
    dated by its latest document and counted, so repetition does not crowd other facts out of an answer; `by_count`
    then puts the most-repeated first (who emailed whom most)."""
    grouped={}; real=merge
    for r in sorted(rows,key=lambda r:(r['date'],r['cable'],r['paragraph']),reverse=True):
        key=(r['subject'],r['predicate'],r['object']) if real else (r['subject'],r['predicate'],r['object'],r['date'],r['until_date'])
        if key not in grouped:grouped[key]={**r,'mark':marking.label(r['classification'],r['controls']),'citations':[],'count':0,'agencies':[]}
        item=grouped[key]
        citation={'cable':r['cable'],'paragraph':r['paragraph'],'mark':marking.label(r['classification'],r['controls'])}
        if r.get('quote'):citation['quote']=r['quote']
        item['count']+=r.get('n') or 1
        if r['agency'] not in item['agencies']:item['agencies'].append(r['agency'])
        if r['cable'] and len(item['citations'])<3 and citation not in item['citations']:item['citations'].append(citation)
    facts=list(grouped.values())
    if by_count:facts.sort(key=lambda f:-f['count'])  # stable: newest first among equals
    return facts[:limit]

def build_id():
    """Changes whenever the served page or the API code changes; an open tab compares it and reloads itself."""
    import hashlib
    here=Path(__file__).parent
    return hashlib.sha256(b''.join((here/f).read_bytes() for f in ['static/index.html','static/views.js','app.py','cdr.py','marking.py'])).hexdigest()[:12]
BUILD=build_id()

def prioritised(facts,ids):
    """Order facts for an answer about `ids`: what touches them first, structure before events before identifiers
    before calls, newest first within each. Without this a well-connected entity's answer is its 24 newest edges,
    which are usually phone calls two hops away."""
    rank={p:i for i,g in enumerate(['structure','events','identifiers','communications']) for p in predicate_groups().get(g,[])}
    wanted=set(ids)
    return sorted(facts,key=lambda f:(not (f['subject'] in wanted or f['object'] in wanted),rank.get(f['predicate'],1)))  # stable: keeps newest-first

@app.get('/',response_class=HTMLResponse)
def home():  # package-relative, independent of the data ROOT
    return HTMLResponse((Path(__file__).parent/'static/index.html').read_text().replace('__BUILD__',BUILD),headers={'Cache-Control':'no-store'})

@app.get('/static/views.js')
def views_js():
    return Response((Path(__file__).parent/'static/views.js').read_text(encoding='utf-8'),media_type='application/javascript',headers={'Cache-Control':'no-store'})

@app.get('/api/health')
def health():
    return {'status':'ok' if document_count() else 'empty','validated':document_count(),'synthetic':store.dataset_info()['synthetic'],'dataset':store.dataset()}

def document_count():
    """Source documents in this dataset: validated cables, or the documents table of a dataset that has no cables."""
    def make():
        with connect() as db:
            return db.execute("SELECT count(*) FROM cables WHERE state='validated'").fetchone()[0] or db.execute('SELECT count(*) FROM documents').fetchone()[0]
    return cached(('documents',),make)

def warm():
    """Build every dataset's caches once, in the background, so the first visitor to a large dataset does not wait."""
    for name in store.datasets():
        token=store.select(name)
        try:
            started=time.time(); stats(); list_entities(); network()
            if large():name_index()
            log.info('warm: %s ready in %.1fs',name,time.time()-started)
        except Exception as e:
            log.warning('warm: %s failed: %s: %s',name,type(e).__name__,str(e)[:200])
        finally:store.reset(token)

@app.on_event('startup')
def warm_in_background():
    if os.getenv('INTELDOC_WARM','1')!='0':threading.Thread(target=warm,daemon=True,name='warm').start()

@app.get('/api/stats')
def stats(persona:Persona='secret'):
    def make():
        rows=visible(persona)
        with connect() as db:
            states=dict(db.execute('SELECT state,count(*) FROM cables GROUP BY state'))
        return {'documents':document_count(),'entities':len(allowed_ids(persona)),'facts':len(compact(rows,10**9)),'states':states,'events':len(world()['events'])}
    counts=cached(('stats',persona),make)
    with connect_spend() as db:
        spend=db.execute('SELECT COALESCE(sum(COALESCE(actual,reserved)),0) FROM spend').fetchone()[0]
    return {**counts,'spend':round(spend,4)}

@app.get('/api/entities')
def list_entities(q:str='',persona:Persona='secret'):
    allowed=allowed_ids(persona)
    from itertools import islice  # stop at fifty: a large dataset has tens of thousands of names
    return list(islice((public_entity(e['id']) for e in entities().values() if e['id'] in allowed and (not q or q.casefold() in (e['name']+' '+' '.join(e['aliases'])).casefold())),50))

class Question(BaseModel):
    question:str=Field(min_length=1,max_length=1000)
    persona:Persona='secret'
    entity_id:str|None=None

YEARS=r'\b(?:199\d|20[01]\d|202[0-7])\b'

def name_index():
    """Lower-cased name or alias (three characters or more) -> entity ids, best-connected first."""
    def make():
        degree={}
        for r in visible('secret'):
            for k in ('subject','object'):degree[r[k]]=degree.get(r[k],0)+1
        out={}
        for e in sorted(entities().values(),key=lambda e:-degree.get(e['id'],0)):
            for n in {e['name'].casefold()}|{a.casefold() for a in e['aliases']}:
                if len(n)>=3:out.setdefault(' '.join(re.findall(r"[\w@.&'-]+",n)),[]).append(e['id'])
        return out
    return cached(('names',),make)

def retrieve(body:Question):
    """Deterministic two-hop retrieval shared by the Investigate and Workspace pages."""
    rows=visible(body.persona)
    allowed=allowed_ids(body.persona)
    text=body.question.casefold()
    hits={}
    if large():
        # Thousands of names, many of them short: match whole words through an index instead of scanning for substrings.
        words=re.findall(r"[\w@.&'-]+",text); index=name_index()
        for size in range(min(6,len(words)),0,-1):
            for i in range(len(words)-size+1):
                phrase=' '.join(words[i:i+size])
                for id in index.get(phrase,())[:20]:
                    if id in allowed and len(phrase)>len(hits.get(id,'')):hits[id]=phrase
    else:
      for e in entities().values():
        if e['id'] in allowed:
            found=[n for n in [e['name']]+e['aliases'] if n.casefold() in text]
            if found:hits[e['id']]=max(found,key=len)
    # Prefer the longest matching name: "Anzures Ibarra" must not also match the entity known only as "Anzures".
    matches=[entities()[id] for id,n in hits.items() if not any(o!=id and n.casefold()!=m.casefold() and n.casefold() in m.casefold() for o,m in hits.items())]
    if body.entity_id:
        matches=[entities()[body.entity_id]] if body.entity_id in allowed else []
    ids=[e['id'] for e in matches]
    years=re.findall(YEARS,text)
    if years:
        lo,hi=min(years)+'-01-01',max(years)+'-12-31'
        rows=[r for r in rows if (r['date']<=hi and (r['until_date']>lo if r['until_date'] else r['date']>=lo))]
    ents=entities()
    if ids:
        selected=graph_rows(body.persona,ids,2,rows,**({'lo':lo,'hi':hi} if years else {}))
    else:
        tokens=set(re.findall(r'[a-z]{4,}',text))-{'what','which','show','with','from','about','does','have','that','were','their','when','where'}
        selected=[r for r in rows if any(t in (ents[r['subject']]['name']+' '+ents[r['object']]['name']+' '+r['predicate']).casefold() for t in tokens)]
    asked=[]
    def asks(*words):  # whole words: 'controlled' must not read as 'led'
        hit=any(re.search(r'\b'+w+r'\b',text) for w in words); asked.append(hit); return hit
    if asks('company','companies','front'):selected=[r for r in selected if any(ents[r[k]]['kind']=='company' for k in ['subject','object'])]
    def near(rows):  # a relation-specific question about a named entity is answered about that entity, not its neighbours
        hit=[r for r in rows if r['subject'] in ids or r['object'] in ids] if ids else []
        return hit or rows
    if asks('leader','leads','led','leadership'):selected=near([r for r in selected if r['predicate']=='leads'])
    if asks('corridor','corridors','plaza','plazas','crossing','crossings','route','routes'):selected=[r for r in selected if any(ents[r[k]]['kind']=='corridor' for k in ['subject','object'])]
    if asks('control','controls','controlled'):selected=near([r for r in selected if r['predicate']=='controls'])
    if asks('member','members','membership'):selected=near([r for r in selected if r['predicate'] in ('member_of','leads')])
    if asks('owner','owners','owns','owned','nominee'):selected=near([r for r in selected if r['predicate'] in ('owns','nominee_for')])
    real=bool(store.dataset_info().get('document_noun')); most=False
    if real:selected=[r for r in selected if r['subject']!=r['object']]  # a name read as its own counterpart says nothing
    if real:  # the vocabulary of a dataset read from real documents
        if asks('deal','deals','transaction','transactions','party'):selected=near([r for r in selected if any(ents[r[k]]['kind']=='deal' for k in ['subject','object'])])
        if asks('met','meet','meets','meeting','meetings'):selected=near([r for r in selected if r['predicate']=='met_with'])
        if asks('report','reports','reported','boss','manager'):selected=near([r for r in selected if r['predicate']=='reports_to'])
        if asks('work','works','worked','employer','employed'):selected=near([r for r in selected if r['predicate']=='works_for'])
    if asks('call','called','calls','phone','phoned','spoke','talk','talked','email','emails','emailed','wrote'):
        most=real
        # A call question is about someone: with no recognised name or number there is nothing to answer.
        selected=[r for r in rows if r['predicate'] in predicate_groups().get('communications',[]) and (r['subject'] in ids or r['object'] in ids)] if ids else []
    if ids and not any(asked):
        # An open question about a named entity ("Who is X?", "What happened in Y in 2020?"): lead with what touches it.
        facts=prioritised(compact(selected,10**6,merge=real),ids)[:24]
    elif most and ids:
        # Who someone wrote to and who wrote to them are different answers: the busiest of each, sent first.
        ranked=compact(selected,10**6,merge=True,by_count=True)
        sent=[f for f in ranked if f['subject'] in ids]; received=[f for f in ranked if f['subject'] not in ids]
        take=max(12,24-min(12,len(received)))
        facts=sent[:take]+received[:24-len(sent[:take])]
    else:
        facts=compact(selected,24,merge=real,by_count=most)
    ambiguity=len(matches)>1 and not body.entity_id and any(len([e for e in matches if alias in e['aliases']])>1 for entity in matches for alias in entity['aliases'] if alias.casefold() in text)
    if ambiguity:facts=[]
    noun=store.dataset_info().get('document_noun')
    summary=('This name identifies more than one person.' if ambiguity and not store.dataset_info()['synthetic'] else 'This alias identifies more than one fictional person. Select an entity below to disambiguate.' if ambiguity else (f'Found {len(facts)} supported relationships in the {noun}s. Each statement below links to the {noun} it was read from.' if facts else f'No supported relationships were found in the {noun}s. Try a full name, a company, or a sample question.') if noun else f'Found {len(facts)} supported relationships in the accessible reporting. Each statement below links to its original paragraph.' if facts else 'No supported relationships were found in the accessible reporting. Try a canonical entity name, place, or a sample question.')
    return {'summary':summary,'facts':facts,'entities':matches,'related_entities':[entities()[id] for id in sorted({f[k] for f in facts for k in ['subject','object']})],'ambiguous':ambiguity,'allowed':allowed}

@app.post('/api/query')
def query(body:Question):
    r=retrieve(body); facts,matches,ambiguity,allowed,summary=r['facts'],r['entities'],r['ambiguous'],r['allowed'],r['summary']
    answer=[]
    mode='Deterministic graph retrieval · 2 hops · offline answer'
    cfg=load_config()
    query_provider=cfg.get('query_provider','offline')
    if query_provider not in ('offline','authored') and facts and not ambiguity:
        try:
            provider=provider_from_config({**cfg,'provider':query_provider})
            accessible_names={id:entities()[id] for id in allowed}
            answer=answer_question(body.question,facts,accessible_names,provider,cfg)
            mode=f'{query_provider} evidence selection · quote-verified citations'
            summary=('The model selected the following source-grounded answer.' if answer else
                     'The model found no answer supported by the retrieved evidence.')
        except BudgetExceeded:
            raise HTTPException(402,'Model spend cap reached; no unverified answer returned')
        except ValueError:
            raise HTTPException(502,'Model configuration or evidence validation failed; no unverified answer returned')
        except Exception:
            raise HTTPException(503,'Model provider unavailable; no unverified answer returned')
    return {'summary':summary,'answer':answer,'facts':facts,'entities':[public_entity(e['id']) for e in matches],'related_entities':[public_entity(e['id']) for e in r['related_entities']],'ambiguous':ambiguity,'mode':mode,'persona':body.persona,'trail':domain_trail(facts)}

def brief_provider(cfg):
    """The model that writes workspace briefs: anthropic when a key is present (or brief_provider says so), else none."""
    choice=cfg.get('brief_provider','auto')
    key_env=cfg.get('anthropic_key_env','CORPUSCLE_ANTHROPIC_KEY')
    if choice=='offline' or (choice=='auto' and not (os.getenv(key_env) or os.getenv('ANTHROPIC_API_KEY'))):return None,None
    settings={**cfg,'provider':'anthropic','anthropic_model':cfg.get('anthropic_model') or 'claude-haiku-5-5',
              'input_usd_per_million':cfg.get('input_usd_per_million') or 0.10,'output_usd_per_million':cfg.get('output_usd_per_million') or 0.50,
              'max_spend_usd':cfg.get('brief_spend_cap_usd',25),'anthropic_key_env':key_env,'anthropic_effort':'low','anthropic_thinking':'disabled'}
    return provider_from_config(settings),settings

BRIEFS={}

@app.post('/api/brief')
def brief(body:Question):
    """Workspace answer: plain-English paragraphs, each backed by the facts (and citations) it was written from, plus the raw data behind them."""
    r=retrieve(body); facts=r['facts']
    names={**entities()}
    cited=[c for f in facts for c in f['citations']]
    cable_ids=sorted({c['cable'] for c in cited if not c['cable'].startswith('FBI-CDR-')})
    call_ids=sorted({c['cable'] for c in cited if c['cable'].startswith('FBI-CDR-')})
    agencies=sorted({a for f in facts for a in f['agencies']})
    cables=[]
    if cable_ids:
        with connect() as db:
            for cid in cable_ids:
                row=db.execute("SELECT record FROM cables WHERE id=? AND state='validated'",(cid,)).fetchone()
                if not row:
                    d=db.execute('SELECT * FROM documents WHERE id=?',(cid,)).fetchone()
                    if d:cables.append({'id':cid,'agency':d['agency'],'date':d['date'],'subject':d['subject'],'paragraphs':1,'classification':'U'})
                    continue
                c=Cable.model_validate_json(row[0])
                open_doc=body.persona=='secret' or c.classification=='U'
                cables.append({'id':cid,'agency':c.agency,'date':str(c.report_date),'subject':c.subject if open_doc else 'Accessible portion of synthetic reporting','paragraphs':len(c.paragraphs),'classification':c.classification})
    # Partner call records for the raw-data view: those cited by the facts, plus calls among the people behind the
    # answer (people named in the facts and participants of its events), within the question's years when it names any.
    call_records=[]
    if body.persona=='secret' and facts:
        by_event={e['id']:e for e in world()['events']}
        people=set()
        for f in facts:
            for k in ('subject','object'):
                e=entities()[f[k]]
                if e['kind']=='person':people.add(e['id'])
                elif e['kind']=='event':people|={x['id'] for x in by_event.get(e['id'],{}).get('participants',[]) if entities().get(x['id'],{}).get('kind')=='person'}
        years=re.findall(YEARS,body.question)
        lo,hi=(min(years)+'-01-01',max(years)+'-12-31T23:59:59') if years else ('0000','9999')
        cited_ids={c.replace('FBI-CDR-','') for c in call_ids}
        with connect() as db:
            rows=[]; total_related=0
            if people:
                q=','.join('?'*len(people))
                # Calls among the people behind the answer; when only one person is involved, that person's calls.
                where=(f'caller_person IN ({q}) AND callee_person IN ({q})' if len(people)>1 else f'(caller_person IN ({q}) OR callee_person IN ({q}))')+" AND caller_person IS NOT NULL AND callee_person IS NOT NULL AND call_start BETWEEN ? AND ?"
                args=list(people)*2+[lo,hi]
                total_related=db.execute(f'SELECT count(*) FROM cdr WHERE {where}',args).fetchone()[0]
                rows=db.execute(f'SELECT record_id,call_start,duration_seconds,caller_person,callee_person,caller_label,callee_label FROM cdr WHERE {where} ORDER BY call_start DESC LIMIT 300',args).fetchall()
            if cited_ids:
                q=','.join('?'*len(cited_ids))
                rows=list(db.execute(f'SELECT record_id,call_start,duration_seconds,caller_person,callee_person,caller_label,callee_label FROM cdr WHERE record_id IN ({q})',list(cited_ids)).fetchall())+[x for x in rows if x['record_id'] not in cited_ids]
        ents=entities()
        for row in rows:
            call_records.append({'id':'FBI-CDR-'+row['record_id'],'call_start':row['call_start'],'duration_seconds':row['duration_seconds'],'caller':row['caller_person'],'caller_name':ents[row['caller_person']]['name'] if row['caller_person'] else row['caller_label'],'callee':row['callee_person'],'callee_name':ents[row['callee_person']]['name'] if row['callee_person'] else row['callee_label'],'caller_label':row['caller_label'],'callee_label':row['callee_label'],'cited':row['record_id'] in cited_ids})
    paragraphs=[]; mode='Composed from the graph facts'; model=None
    if facts and not r['ambiguous']:
        cfg=load_config(); provider,settings=brief_provider(cfg)
        key=(store.dataset(),body.question.strip().casefold(),body.persona,marks.version(),bool(provider))
        if key in BRIEFS:
            paragraphs,mode,model=BRIEFS[key]
        else:
            if provider is not None:
                for attempt in range(2):  # one retry: a truncated or malformed model reply is transient
                    try:
                        paragraphs=narrate.write(body.question,facts,names,body.persona,provider,settings,*dataset_words())
                        model=settings['anthropic_model']; mode=f'Written by {model} from the graph facts, checked against them'
                        break
                    except BudgetExceeded:
                        mode='Model spend cap reached; composed from the graph facts instead'; break
                    except Exception as e:
                        log.warning('brief: model attempt %d failed for %r: %s: %s',attempt+1,body.question[:80],type(e).__name__,str(e)[:300].replace(chr(10),' '))
                        mode=f'Model brief unavailable ({type(e).__name__}); composed from the graph facts instead'
            if not paragraphs:
                paragraphs=narrate.compose(body.question,facts,names,body.persona,len(cable_ids),agencies,len(call_ids),*dataset_words())
            if provider is None or model:  # cache only what will not improve on a retry
                if len(BRIEFS)>500:BRIEFS.clear()
                BRIEFS[key]=(paragraphs,mode,model)
    trail=domain_trail(facts)
    if trail['hops'] and paragraphs:
        pairs={}
        for h in trail['hops']:pairs.setdefault((h['from_name'],h['to_name']),[]).append(h)
        parts=[]
        for (a,b),hs in pairs.items():
            kinds=sorted({h['predicate'].replace('_',' ') for h in hs})
            parts.append(f"from the {a} graph into the {b} graph through {len(hs)} relationship{'s' if len(hs)!=1 else ''} ({', '.join(kinds)}), for example {hs[0]['subject_name']} to {hs[0]['object_name']} on {hs[0]['date']}")
        paragraphs=paragraphs+[{'title':'Across organizations','text':f"This answer crosses organizational boundaries: {'; '.join(parts)}. Each organization is its own sub-graph; the search followed the relationship across and continued in the other graph.",'facts':sorted({h['fact_index'] for h in trail['hops']})}]
    related=[r for r in call_records if not r['cited']]
    if related and not any(f['predicate']=='called' for f in facts):
        names_in=sorted({r[k+'_name'] for r in related for k in ('caller','callee') if r[k]})
        dates=sorted(r['call_start'][:10] for r in related)
        total=max(total_related,len(related)); span=f'between {dates[0]} and {dates[-1]}' if dates[0]!=dates[-1] else f'on {dates[0]}'
        paragraphs=paragraphs+[{'title':'Partner call records','text':f'Separately, FBI call records (Unclassified//FOUO) hold {total} call{"s" if total!=1 else ""} {"among" if len(people)>1 else "involving"} the people connected to this answer{" in the years the question names" if years else ""}, {span}: {", ".join(names_in[:8])}{", and others" if len(names_in)>8 else ""}. {"The " + str(len(related)) + " most recent are" if total>len(related) else "They are"} listed under Call records.','facts':[],'citations':[{'cable':r['id'],'paragraph':0,'mark':'U//LES'} for r in related[:3]]}]
    note=[p for p in paragraphs if p['text'].startswith('Only Unclassified')]
    paragraphs=[p for p in paragraphs if p not in note]+note  # the access note stays last, after any appended paragraphs
    for p in paragraphs:
        seen=[]
        for i in p['facts']:
            for c in facts[i]['citations']:
                if c not in seen:seen.append(c)
        p['citations']=seen[:8]
    return {'question':body.question,'persona':body.persona,'summary':r['summary'],'paragraphs':paragraphs,'facts':facts,'entities':[public_entity(e['id']) for e in r['entities']],'related_entities':[public_entity(e['id']) for e in r['related_entities']],'ambiguous':r['ambiguous'],'trail':trail,
            'cables':cables,'call_records':call_records,'agencies':agencies,'mode':mode,'model':model,'remarked':len(marks.overrides())}

def sync_neo(entity=None):
    """Push the current re-marks (or one entity's aliases) to Neo4j so its traversals see them at once."""
    if not neo.ready():return
    try:
        if entity:neo.set_aliases(entity,entities()[entity]['aliases'])
        else:neo.apply_marks(marks.overrides())
    except Exception as e:
        log.warning('neo4j: override sync failed (%s: %s); falling back to the in-memory edge list',type(e).__name__,str(e)[:160]); neo.disable()

class CypherQuery(BaseModel):
    query:str=Field(min_length=1,max_length=4000)
    persona:Persona='secret'

@app.post('/api/cypher')
def cypher(body:CypherQuery):
    """Developer console: one read-only Cypher statement against the graph store."""
    if body.persona!='secret':raise HTTPException(403,'The Cypher console reads the whole graph and is available at Unclassified//FOUO access only')
    if not neo.ready():raise HTTPException(503,'Neo4j is not the graph store on this server')
    try:return neo.console(body.query)
    except Exception as e:raise HTTPException(400,f'{type(e).__name__}: {str(e)[:500]}')

def marks_listing():
    return [{**o,'mark':marking.label(o['classification'],o['controls']),'published_mark':marking.label(o['original_classification'],o['original_controls'])} for o in marks.listing()]

class MarkChange(BaseModel):
    cable:str=Field(min_length=1,max_length=80)
    paragraph:int=Field(ge=1,le=50)
    classification:Literal['S','U']
    persona:Persona='secret'

@app.get('/api/marks')
def list_marks():return {'overrides':marks_listing()}

@app.post('/api/marks')
def set_mark(body:MarkChange):
    if body.persona!='secret':raise HTTPException(403,'Handling marks can be changed at Unclassified//FOUO access only in this demo')
    try:classification,controls=marks.set_mark(body.cable,body.paragraph,body.classification)
    except KeyError:raise HTTPException(404,'No such paragraph')
    BRIEFS.clear(); bump_version(); sync_neo()
    return {'cable':body.cable,'paragraph':body.paragraph,'mark':marking.label(classification,controls),'overrides':marks_listing()}

class AliasChange(BaseModel):
    entity:str=Field(min_length=1,max_length=80)
    alias:str=Field(min_length=1,max_length=aliases.MAX_LENGTH)
    persona:Persona='secret'

@app.get('/api/aliases')
def list_aliases():return {'aliases':aliases.listing()}

@app.get('/api/entity/{id}')
def entity_card(id:str,persona:Persona='secret'):
    if id not in allowed_ids(persona):raise HTTPException(404,'No accessible entity')
    e=public_entity(id); base=base_entities()[id]
    return {**e,'published_aliases':base['aliases'],'added_aliases':[a for a in e['aliases'] if a not in base['aliases']],
            'shared_aliases':sorted({a for a in e['aliases'] for o in entities().values() if o['id']!=id and a in o['aliases']}),
            'degree':sum(1 for r in visible(persona) if id in (r['subject'],r['object']))}

@app.post('/api/aliases')
def add_alias(body:AliasChange):
    if body.entity not in allowed_ids(body.persona):raise HTTPException(404,'No accessible entity')
    try:alias=aliases.add(body.entity,body.alias)
    except ValueError as e:raise HTTPException(422,str(e))
    BRIEFS.clear(); bump_version(); sync_neo(body.entity)
    return entity_card(body.entity,body.persona)

@app.delete('/api/aliases')
def remove_alias(entity:str,alias:str,persona:Persona='secret'):
    if entity not in base_entities():raise HTTPException(404,'No such entity')
    aliases.remove(entity,alias); BRIEFS.clear(); bump_version(); sync_neo(entity)
    return entity_card(entity,persona)

@app.delete('/api/marks')
def reset_marks(persona:Persona='secret'):
    if persona!='secret':raise HTTPException(403,'Handling marks can be changed at Unclassified//FOUO access only in this demo')
    marks.clear(); BRIEFS.clear(); bump_version(); sync_neo()
    return {'overrides':[]}

@app.get('/api/graph/{id}')
def graph(id:str,persona:Persona='secret'):
    rows=visible(persona); allowed=allowed_ids(persona)
    if id not in allowed:raise HTTPException(404,'No accessible entity')
    facts=prioritised(compact(graph_rows(persona,[id],1,rows),10**6),[id])[:40]
    ids={r[k] for r in facts for k in ['subject','object']}|{id}
    return {'nodes':[public_entity(i) for i in sorted(ids)],'edges':facts,'center':id,'truncated':len(facts)==40}

@app.get('/api/timeline/{id}')
def timeline(id:str,persona:Persona='secret'):
    data=graph(id,persona)
    return sorted(data['edges'],key=lambda f:f['date'])

@app.get('/api/cables/{id}')
def cable(id:str,persona:Persona='secret'):
    with connect() as db:r=db.execute("SELECT record FROM cables WHERE id=? AND state='validated'",(id,)).fetchone()
    if not r:return source_document(id)
    c=Cable.model_validate_json(r[0])
    current=marks.overrides(); remarked=set()
    for p in c.paragraphs:
        if (id,p.number) in current:
            p.classification,p.controls=current[(id,p.number)][0],[x for x in current[(id,p.number)][1].split(',') if x]; remarked.add(p.number)
    document_class='S' if any(p.classification=='S' for p in c.paragraphs) else 'U'
    visible_p=[p for p in c.paragraphs if persona=='secret' or p.classification=='U']
    if not visible_p:raise HTTPException(404,'No accessible cable')
    calls=[]
    if persona=='secret':
        from .cdr import corroboration
        event=next((e for e in world()['events'] if e['id']==c.event_id),None)
        people=[i for p in visible_p for f in p.facts for i in [f.subject,f.object] if entities().get(i,{}).get('kind')=='person']
        for item in corroboration(people,event['date'] if event else str(c.report_date)):
            calls.append({**item,'a_name':entities()[item['a']]['name'],'b_name':entities()[item['b']]['name'],'records':[{**r,'caller_name':entities()[r['caller']]['name'] if r['caller'] in entities() else r['caller']} for r in item['records']]})
    open_doc=persona=='secret' or document_class=='U'
    return {'id':id,'agency':c.agency,'date':str(c.report_date),'subject':c.subject if open_doc else 'Accessible portion of synthetic reporting','place':c.place,'source':c.source_id if open_doc else 'Withheld','reliability':c.reliability if open_doc else 'Withheld','paragraphs':[{'number':p.number,'mark':marking.label(p.classification,p.controls),'classification':p.classification,'text':p.text,'remarked':p.number in remarked} for p in visible_p],'redacted':len(c.paragraphs)-len(visible_p),'synthetic':True,'corroborating_calls':calls,'remarkable':persona=='secret'}

def source_document(id):
    """A document of a dataset that has no cables (an email): its header, the sentences facts were read from, and
    its text when the dataset's documents_dir holds the file. Shaped like a cable so the same viewer shows it."""
    with connect() as db:
        d=db.execute('SELECT * FROM documents WHERE id=?',(id,)).fetchone()
        if not d:raise HTTPException(404,'No accessible cable')
        quotes=[dict(q) for q in db.execute('SELECT e.subject,e.predicate,e.object,x.quote FROM evidence e JOIN evidence_extra x ON x.rid=e.rowid WHERE e.cable=? AND x.quote IS NOT NULL',(id,))]
        flags=[dict(f) for f in db.execute('SELECT flag,quote FROM flags WHERE document=?',(id,))]
    ents=entities()
    for q in quotes:q.update(subject_name=ents[q['subject']]['name'],object_name=ents[q['object']]['name'])
    text=document_text(d['path'])
    body=text if text is not None else '\n\n'.join(dict.fromkeys(q['quote'] for q in quotes+flags)) or 'The text of this document is not connected to this server.'
    return {'id':id,'kind':'email','agency':d['agency'],'date':d['date'],'subject':d['subject'] or '(no subject)','place':'','source':d['sender'],'reliability':'',
            'from':d['sender'],'to':[x for x in (d['recipients'] or '').split(', ') if x],'cc':[x for x in (d['cc'] or '').split(', ') if x],'folder':d['folder'],
            'paragraphs':[{'number':0,'mark':marking.OPEN,'classification':'U','text':body,'remarked':False}],'full_text':text is not None,'quotes':quotes,'flags':flags,
            'redacted':0,'synthetic':False,'corroborating_calls':[],'remarkable':False}

def document_text(path):
    """Body of a source email from the dataset's documents_dir, or None when the directory or file is not there."""
    root=store.dataset_info().get('documents_dir')
    if not root or not path:return None
    base=Path(root).resolve(); file=(base/path).resolve()
    if base not in file.parents or not file.is_file():return None
    import email
    msg=email.message_from_bytes(file.read_bytes())
    part=next((p for p in msg.walk() if p.get_content_type()=='text/plain'),msg)
    raw=part.get_payload(decode=True) or b''
    return raw.decode(part.get_content_charset() or 'utf-8','replace').strip()

@app.get('/api/cables/{id}/xml')
def xml(id:str,persona:Persona='secret'):
    with connect() as db:r=db.execute("SELECT record FROM cables WHERE id=? AND state='validated'",(id,)).fetchone()
    if not r:raise HTTPException(404)
    c=Cable.model_validate_json(r[0])
    if persona=='unclassified' and c.classification=='S':raise HTTPException(403,'The full document contains paragraphs this persona may not see')
    return Response(render(c,display=True),media_type='application/xml')

@app.get('/api/cdr/{record_id}')
def cdr_record(record_id:str,persona:Persona='secret'):
    if persona!='secret':raise HTTPException(403,'Partner call records are not available at Unclassified access')
    with connect() as db:r=db.execute('SELECT * FROM cdr WHERE record_id=?',(record_id.replace('FBI-CDR-',''),)).fetchone()
    if not r:raise HTTPException(404,'No such record')
    r=dict(r)
    def side(label,person,basis):
        e=entities().get(person) if person else None
        return {'label':label,'person':person,'name':e['name'] if e else None,'kind':e['kind'] if e else None,'basis':json.loads(basis) if basis else None,
                'known_number':any(x['name']==label for x in entities().values() if x['kind']=='identifier')}
    return {'record_id':r['record_id'],'provider':r['provider'],'handling':marking.RESTRICTED,'call_start':r['call_start'],'duration_seconds':r['duration_seconds'],'call_type':r['call_type'],
            'caller':side(r['caller_label'],r['caller_person'],r['caller_window']),'callee':side(r['callee_label'],r['callee_person'],r['callee_window']),'synthetic':True}

@app.get('/api/scorecard')
def scorecard():
    if not store.dataset_info()['synthetic']:return {'available':False,'reason':'The scorecard measures the synthetic corpus against its generator; this dataset has no generator.'}
    s=score()
    if s.get('partner_cdr'):s['partner_cdr']={**s['partner_cdr'],'handling':marking.RESTRICTED}
    return s

@app.get('/api/world')
def world_summary():
    w=world(); by_id=entities()
    organizations=[]
    for o in (top_organizations(40) if large() else w['entities']):
        if o['kind']!='organization':continue
        organizations.append({'id':o['id'],'name':o['name'],'base':o['place'],'founded':o.get('founded'),'profile':o.get('profile',''),
            'leadership':[{'person':by_id[l['person']]['name'],'from':l['from'],'to':l['to'],'secret_only':bool(l.get('secret_only'))} for l in o.get('leadership',[])],
            'alliances':[{'with':by_id[a['with']]['name'],'from':a['from'],'to':a['to']} for a in o.get('alliances',[])],
            'fractures':[{'leader':by_id[f['departing_leader']]['name'],'to':by_id[f['destination_org']]['name'],'date':f['date']} for f in o.get('fractures',[])]})
    kinds={}
    for e in w['entities']:kinds[e['kind']]=kinds.get(e['kind'],0)+1
    return {'status':w.get('status'),'notes':w.get('notes',''),'organizations':organizations,'entity_counts':kinds,'events':len(w['events']),
            'authored_people':sum(1 for e in w['entities'] if e['kind']=='person' and e.get('authored')),
            'authored_events':sum(1 for e in w['events'] if e.get('seed_event')),
            'corridors':[{'name':c['name'],'kind':c.get('corridor_kind'),'places':c.get('places',[]),'control':[{'organization':by_id[x['organization']]['name'],'from':x['from'],'to':x['to']} for x in c.get('control_history',[])]} for c in w['entities'] if c['kind']=='corridor']}


@app.get('/api/runtime')
def runtime():
    cfg=load_config()
    # The served corpus records how it was generated; that beats the serving config for the narrative labels.
    with connect() as db:
        row=db.execute("SELECT value FROM metadata WHERE key='generation_settings'").fetchone()
        authored=db.execute("SELECT count(*) FROM cables WHERE state='validated' AND record LIKE '%\"authored\":true%'").fetchone()[0]
    generated=json.loads(row[0]) if row else {}
    store_info=neo.info()
    return {'build':BUILD,'dataset':store.dataset_info(),'datasets':[store.dataset_info(n) for n in store.datasets()],'predicate_groups':predicate_groups(),'personas':marking.PERSONAS,'graph_store':f"Neo4j {store_info['version']} ({store_info['edition']})" if store_info else 'SQLite edge list, in memory','neo4j':store_info,
            'query_provider':cfg.get('query_provider','offline'),
            'narrative_provider':generated.get('provider') or cfg.get('provider','offline'),
            'extraction':generated.get('extraction') or cfg.get('extraction','deterministic'),
            'authored':authored>0 or bool(cfg.get('narratives_dir')),'authored_count':authored,
            'generation_model':generated.get('anthropic_model') or generated.get('openai_model') or generated.get('ollama_model'),
            'model':cfg.get('openai_model') if cfg.get('query_provider')=='openai' else cfg.get('ollama_model')}


PREDICATE_GROUPS={'structure':['leads','member_of','controls','allied_with','split_from','owns','nominee_for'],
                  'events':['participated_in','linked_to','occurred_at','transited','supported','involved_in','arrested_in','killed_in','extradited_in','released_in','elected_in','removed_in','paid_in','designated_in'],
                  'identifiers':['uses'],'communications':['called']}

def dataset_words():
    """(document noun, communication predicates) of a dataset read from real documents; (None, ()) for cables."""
    noun=store.dataset_info().get('document_noun')
    return noun,tuple(predicate_groups().get('communications',[])) if noun else ()

def predicate_groups():
    """The relationship families the filters and views use; a dataset may name its own in dataset.json."""
    return store.dataset_info().get('predicate_groups') or PREDICATE_GROUPS

def top_organizations(limit):
    """The organizations with the most evidence, for views that cannot show every one of a large dataset."""
    def make():
        ents=entities(); n={}
        for r in visible('secret'):
            for k in ('subject','object'):
                if ents[r[k]]['kind']=='organization':n[r[k]]=n.get(r[k],0)+1
        return [ents[i] for i in sorted(n,key=lambda i:-n[i])]
    return cached(('toporgs',),make)[:limit]

def filtered_rows(persona,predicates='',year_from=None,year_to=None,agencies='',kinds=''):
    rows=visible(persona)
    preds={x for x in predicates.split(',') if x}
    for group,members in predicate_groups().items():
        if group in preds:preds|=set(members)
    if preds:rows=[r for r in rows if r['predicate'] in preds]
    agency_set={x for x in agencies.split(',') if x}
    if agency_set:rows=[r for r in rows if r['agency'] in agency_set]
    if year_from or year_to:
        lo,hi=f'{year_from or 2010}-01-01',f'{year_to or 2027}-12-31'
        rows=[r for r in rows if r['date']<=hi and ((r['until_date']>lo) if r['until_date'] else (r['date']>=lo))]
    kind_set={x for x in kinds.split(',') if x}
    if kind_set:
        ents=entities(); rows=[r for r in rows if ents[r['subject']]['kind'] in kind_set and ents[r['object']]['kind'] in kind_set]
    return rows

@app.get('/api/explore')
def explore_graph(persona:Persona='secret',center:str='',hops:int=1,predicates:str='',kinds:str='',year_from:int|None=None,year_to:int|None=None,agencies:str='',limit:int=300):
    """Persona-filtered subgraph for the explorer: deduplicated edges with citation counts, ranked around the centers."""
    hops=max(1,min(hops,3)); limit=max(10,min(limit,1500))
    rows=filtered_rows(persona,predicates,year_from,year_to,agencies,kinds)
    allowed=allowed_ids(persona)
    centers=[c for c in center.split(',') if c] if center else [e['id'] for e in (top_organizations(6) if large() else entities().values()) if e['kind']=='organization']
    centers=[c for c in centers if c in allowed]
    if center and not centers:raise HTTPException(404,'No accessible entity')
    if centers:
        preds={x for x in predicates.split(',') if x}
        for group,members in predicate_groups().items():
            if group in preds:preds|=set(members)
        window={'lo':f'{year_from or 2010}-01-01','hi':f'{year_to or 2027}-12-31'} if (year_from or year_to) else {}
        selected=graph_rows(persona,centers,hops,rows,predicates=preds or None,agencies={x for x in agencies.split(',') if x} or None,kinds={x for x in kinds.split(',') if x} or None,**window)
    else:selected=rows
    if not selected and not center:selected=rows;touching_fallback=True  # e.g. calls never touch an organization: show the most-cited edges instead
    facts=compact(selected,10**6)
    touching=set(centers)
    facts.sort(key=lambda f:(not (f['subject'] in touching or f['object'] in touching),-f['count'],f['date']),reverse=False)
    unique=len(facts); truncated=unique>limit; facts=facts[:limit]
    degree={}
    for f in facts:
        for k in ['subject','object']:degree[f[k]]=degree.get(f[k],0)+1
    nodes=[{**public_entity(i),'degree':degree[i],'center':i in touching} for i in sorted(degree)]
    return {'nodes':nodes,'edges':facts,'centers':centers,'total_edges':unique,'citations':len(selected),'truncated':truncated,'predicate_groups':predicate_groups()}

@app.get('/api/network')
def network(persona:Persona='secret',year_from:int|None=None,year_to:int|None=None):
    """Aggregates behind the Organizations, People and Calls views: every person with the organization graph they
    belong to, call volume per pair of parties in the period, calls per year, and each organization's structure
    (leaders, allies, corridors, companies) in the period. Counts are of accessible evidence only."""
    def make():
        ents=entities(); dom=domain_of(); allowed=allowed_ids(persona)
        pairs={}
        for r in filtered_rows(persona,'communications',year_from,year_to):
            k=tuple(sorted((r['subject'],r['object'])))
            p=pairs.setdefault(k,[0,r['date'],r['date']]); p[0]+=r.get('n') or 1; p[1]=min(p[1],r['date']); p[2]=max(p[2],r['date'])
        years={}
        for r in filtered_rows(persona,'communications'):years[r['date'][:4]]=years.get(r['date'][:4],0)+(r.get('n') or 1)
        calls={}
        for (a,b),p in pairs.items():
            calls[a]=calls.get(a,0)+p[0]; calls[b]=calls.get(b,0)+p[0]
        structure={}
        for f in compact(filtered_rows(persona,'structure',year_from,year_to),10**6):
            k=(f['subject'],f['predicate'],f['object'])
            if k not in structure or f['count']>structure[k]['count']:structure[k]=f  # contradicting dates: keep the best-cited
        orgs={e['id']:{'id':e['id'],'name':e['name'],'place':e.get('place') or '','leaders':[],'allies':[],'corridors':[],'companies':[]} for e in ents.values() if e['kind']=='organization' and e['id'] in allowed}
        span=lambda f:{'from':f['date'],'until':f['until_date'] or '','citations':f['count']}
        for (s,pred,o),f in sorted(structure.items(),key=lambda x:x[1]['date']):
            if pred=='leads' and o in orgs:orgs[o]['leaders'].append({'id':s,'name':ents[s]['name'],**span(f)})
            elif pred=='controls' and s in orgs:orgs[s]['corridors'].append({'id':o,'name':ents[o]['name'],**span(f)})
            elif pred in ('allied_with','split_from') and s in orgs and o in orgs:
                orgs[s]['allies'].append({'id':o,'name':ents[o]['name'],'predicate':pred,**span(f)})
            elif pred in ('owns','nominee_for') and dom.get(o) in orgs:
                orgs[dom[o]]['companies'].append({'id':o,'name':ents[o]['name'],'person':s,'person_name':ents[s]['name'],'predicate':pred,**span(f)})
        people=[{'id':e['id'],'name':e['name'],'place':e.get('place') or '','domain':dom.get(e['id']) if dom.get(e['id']) in orgs else None,'calls':calls.get(e['id'],0)}
                for e in ents.values() if e['kind']=='person' and e['id'] in allowed]
        numbers=[{'id':i,'name':ents[i]['name'],'calls':n} for i,n in calls.items() if ents[i]['kind']!='person']
        truncated=False
        if large():
            # Too many to draw: the organizations with the most evidence, their busiest people, and the traffic among them.
            keep={o['id'] for o in top_organizations(12)}; orgs={i:o for i,o in orgs.items() if i in keep}; truncated=True
            people=sorted((p for p in people if p['domain'] in orgs),key=lambda p:-p['calls'])[:300]
            for p in people:p['domain']=p['domain'] if p['domain'] in orgs else None
            shown={p['id'] for p in people}
            pairs=dict(sorted(((k,p) for k,p in pairs.items() if k[0] in shown and k[1] in shown),key=lambda x:-x[1][0])[:3000]); numbers=[]
        return {'orgs':list(orgs.values()),'people':people,'numbers':numbers,
                'pairs':[{'a':a,'b':b,'n':p[0],'first':p[1],'last':p[2]} for (a,b),p in pairs.items()],
                'years':sorted(years.items()),'calls':sum(p[0] for p in pairs.values()),'truncated':truncated}
    return cached(('network',persona,year_from,year_to),make)

@app.get('/api/export/graphml')
def export_graphml(persona:Persona='secret',predicates:str='',year_from:int|None=None,year_to:int|None=None,agencies:str=''):
    from lxml import etree as E
    facts=compact(filtered_rows(persona,predicates,year_from,year_to,agencies),10**6)
    ids=sorted({f[k] for f in facts for k in ['subject','object']})
    NS='http://graphml.graphdrawing.org/xmlns'
    root=E.Element('{%s}graphml'%NS,nsmap={None:NS})
    for key,for_,type_ in [('name','node','string'),('kind','node','string'),('place','node','string'),('predicate','edge','string'),('date','edge','string'),('until','edge','string'),('citations','edge','int'),('agencies','edge','string'),('classification','edge','string')]:
        E.SubElement(root,'{%s}key'%NS,id=key,attrib={'for':for_,'attr.name':key,'attr.type':type_})
    g=E.SubElement(root,'{%s}graph'%NS,id='inteldoc-'+persona,edgedefault='directed')
    for i in ids:
        e=entities()[i]; n=E.SubElement(g,'{%s}node'%NS,id=i)
        for key in ['name','kind','place']:E.SubElement(n,'{%s}data'%NS,key=key).text=str(e.get(key,''))
    for k,f in enumerate(facts):
        ed=E.SubElement(g,'{%s}edge'%NS,id=f'e{k}',source=f['subject'],target=f['object'])
        for key,val in [('predicate',f['predicate']),('date',f['date']),('until',f['until_date']),('citations',f['count']),('agencies',','.join(f['agencies'])),('classification',f['mark'])]:
            E.SubElement(ed,'{%s}data'%NS,key=key).text=str(val)
    return Response(E.tostring(root,xml_declaration=True,encoding='utf-8',pretty_print=True),media_type='application/xml',headers={'Content-Disposition':f'attachment; filename="inteldoc-{persona}.graphml"'})

@app.get('/api/export/edges.csv')
def export_edges(persona:Persona='secret',predicates:str='',year_from:int|None=None,year_to:int|None=None,agencies:str=''):
    import csv,io
    facts=compact(filtered_rows(persona,predicates,year_from,year_to,agencies),10**6)
    out=io.StringIO(); w=csv.writer(out)
    w.writerow([':START_ID','subject_name',':TYPE',':END_ID','object_name','date','until','citations:int','agencies','classification','sample_cable','sample_paragraph:int'])
    ents=entities()
    for f in facts:
        c=(f['citations'] or [{'cable':'','paragraph':''}])[0]
        w.writerow([f['subject'],ents[f['subject']]['name'],f['predicate'],f['object'],ents[f['object']]['name'],f['date'],f['until_date'],f['count'],'|'.join(f['agencies']),f['mark'],c['cable'],c['paragraph']])
    return PlainTextResponse(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="inteldoc-{persona}-edges.csv"'})

@app.get('/api/export/nodes.csv')
def export_nodes(persona:Persona='secret'):
    import csv,io
    allowed=allowed_ids(persona)
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(['id:ID','name',':LABEL','place','aliases'])
    for i in sorted(allowed):
        e=entities()[i]; w.writerow([i,e['name'],e['kind'],e['place'],'|'.join(e['aliases'])])
    return PlainTextResponse(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="inteldoc-{persona}-nodes.csv"'})
