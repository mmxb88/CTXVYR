"""Synthetic paired report comparison; use one dedicated temporary directory."""
import json, os, sys, hashlib
from types import SimpleNamespace
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
sys.path.insert(0, os.getcwd())
from tests.test_exchange_trust import ExchangeTrustTests
from tests.test_claim_support import claim
from aco.claim_quarantine import audit_transitive_quarantine
from aco.model_adapter import validate
from aco.sdk import CognitiveSession
from tests.test_journal import T

def audit(name,args):
    if name.startswith(('socket.','subprocess.','os.exec','os.spawn','os.posix_spawn','os.fork','os.system')):
        raise RuntimeError('external operation blocked: '+name)
sys.addaudithook(audit)
if len(sys.argv) != 3 or sys.argv[2] not in ('stage', 'reuse'):
    raise SystemExit('usage: trust_report_parity.py DEDICATED_TEMP_DIR stage|reuse')
root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_dir() or (sys.argv[2] == 'stage' and any(root.iterdir())):
    raise SystemExit('stage requires an empty dedicated temporary directory')
if sys.argv[2] == 'reuse' and not (root / 'index.sqlite').is_file():
    raise SystemExit('reuse requires the staged synthetic fixture')
f=ExchangeTrustTests()
with patch('tempfile.TemporaryDirectory',return_value=SimpleNamespace(name=str(root),cleanup=lambda:None)):
    f.setUp()
try:
    a=f.proof('a',source='b');p=f.proof('p',('a',))
    if sys.argv[2]=='stage': f.stage([a,p,claim()],mandatory=('p',))
    else: f.s=CognitiveSession(f.j,'epoch',T)
    trust=f.trust(a,p)
    counts=[];original=json.loads
    def observe(raw,*args,**kw):
        result=original(raw,*args,**kw)
        if type(result) is dict and result.get('schema') in ('aco-claim-support-v1','aco-source-trust-v1','aco-claim-quarantine-v1','aco-transitive-quarantine-v1'):
            counts.append(result['schema'])
        return result
    with patch.object(json,'loads',side_effect=observe):
        r=f.request(trust); out=validate(f.s,r,f.response(r),caps=f.caps,trust=trust)
    print('audit_report_decodes',len(counts))
    print('request',hashlib.sha256(r.body).hexdigest());print('response',hashlib.sha256(out).hexdigest())
    for name, t in [('valid',trust),('unsigned',replace(trust,attestations=trust.attestations[1:])),('revoked',replace(trust,policy=replace(trust.policy,keys=(f.keys[0],replace(f.keys[1],revoked=True)))) )]:
        raw=audit_transitive_quarantine(f.s,policy=t.policy,attestations=t.attestations,review_at=t.review_at,caps=t.caps)
        print(name,hashlib.sha256(raw).hexdigest())
finally:
    f.doCleanups()
