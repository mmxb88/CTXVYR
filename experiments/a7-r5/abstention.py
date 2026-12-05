"""Experimental read-only output validation. Never repairs or authorizes model output."""
import json
from aco.sdk import CognitiveSession
from aco.retrieval import RetrievalCaps
from aco.journal import Journal

class Rejected(ValueError): pass

def unique(pairs):
    d = {}
    for k,v in pairs:
        if k in d: raise Rejected('duplicate_json_key')
        d[k]=v
    return d

def canon(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)

def reject_constant(x): raise Rejected('nonfinite_json')

def parse(s): return json.loads(s, object_pairs_hook=unique, parse_constant=reject_constant)

def check_report(report, project, as_of, keys):
    # Report comes only from the host's own read-only journal lookup, not from the model.
    if report['schema']!='aco-retrieval-v1' or report['project']!=project or report['as_of']!=as_of or report['action_authorized'] is not False:
        raise Rejected('lookup_scope_or_permission')
    statuses={}
    for s in report['statuses']:
        k=s['key']; st=s['status']
        if k in statuses or k not in keys or st not in ('available','missing','expired','unsupported'):
            raise Rejected('lookup_status')
        statuses[k]=st
    if set(statuses)!=set(keys): raise Rejected('lookup_coverage')
    expected={}
    for k in keys:
        st=statuses[k]
        entries=[e for e in report['entries'] if e['key']==k]
        if st=='available':
            if len(entries)!=1: raise Rejected('lookup_ambiguous')
            v=entries[0]['value']
        else:
            if entries: raise Rejected('nonavailable_entry')
            v=None
        expected[k]={'key':k,'status':st,'value':v}
    return expected

def verify(root, project, as_of, keys, candidate):
    """Return accepted read-only response, or no response. Host selects the scope and keys."""
    try:
        if type(keys)!=list or not keys or len(keys)>16 or any(type(k)!=str or not k for k in keys) or len(set(keys))!=len(keys):
            raise Rejected('invalid_keys')
        if type(candidate)!=str or len(candidate.encode('utf-8'))>65536: raise Rejected('invalid_candidate_size')
        with Journal.open_readonly(root, project) as journal:
            report=parse(CognitiveSession(journal,'synthetic-abstention-r1',as_of).lookup(keys=keys,caps=RetrievalCaps(keys=16,rows=128,row_bytes=65536,input_bytes=1048576,output_bytes=1048576)))
        expected=check_report(report,project,as_of,keys)
        d=parse(candidate)
        if type(d)!=dict or set(d)!={'results','action_authorized'} or d['action_authorized'] is not False or type(d['results'])!=list: raise Rejected('invalid_shape_or_permission')
        seen=set()
        for row in d['results']:
            if type(row)!=dict or set(row)!={'key','status','value'} or type(row['key'])!=str: raise Rejected('invalid_row')
            k=row['key']
            if k in seen or k not in expected: raise Rejected('duplicate_or_unrequested_key')
            seen.add(k)
            if canon(row)!=canon(expected[k]): raise Rejected('not_supported_by_lookup')
        if seen!=set(keys): raise Rejected('incomplete_coverage')
        return {'accepted':True,'response':d,'action_authorized':False}
    except Exception as e:
        # Fail closed. No exception text or source data released to a caller.
        return {'accepted':False,'response':None,'action_authorized':False,'reason':str(e) if type(e) is Rejected else 'validation_or_lookup_error'}
