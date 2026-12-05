"""Experimental deterministic read-only answers; host selects project, time, keys."""
from aco.journal import Journal
from aco.sdk import CognitiveSession
from aco.retrieval import RetrievalCaps
from abstention import parse,check_report,canon,verify

def resolve(root,project,as_of,keys):
    try:
        if type(keys) is not list or not keys or len(keys)>16 or any(type(k) is not str or not k for k in keys) or len(set(keys))!=len(keys):
            raise ValueError('invalid keys')
        with Journal.open_readonly(root,project) as journal:
            report=parse(CognitiveSession(journal,'synthetic-abstention-r1',as_of).lookup(keys=keys,caps=RetrievalCaps(keys=16,rows=128,row_bytes=65536,input_bytes=1048576,output_bytes=1048576)))
        rows=check_report(report,project,as_of,keys)
        candidate=canon({'results':[rows[k] for k in keys],'action_authorized':False})
        return verify(root,project,as_of,keys,candidate)
    except Exception:
        return {'accepted':False,'response':None,'action_authorized':False,'reason':'resolution_error'}
