"""Synthetic two-project journal for R92 official client integration."""
import hashlib,json,pathlib,sys
from aco.journal import Journal
O=pathlib.Path(__file__).resolve().parent
root=O/'unicode'; root.mkdir(exist_ok=False)
journals=root/'journals';journals.mkdir()
values=['école à Québec','東京','مرحبا','e\u0301','é','中文','עברית','한국어','a\tb','"quote"\\','line\nend','🌐','zero','space value']
keys=[f'k{i:02d}' for i in range(16)]
def write(project,key,value,expired=False):
    with Journal(journals,project) as j:
        j.commit('cp-'+key,[dict(id=key+'-1',key=key,kind='constraint',version=1,at='2026-02-01T00:00:00.000000Z',source='r92-synthetic',value=value,supersedes=None,expires='2026-02-02T00:00:00.000000Z' if expired else '2026-03-01T00:00:00.000000Z',evidence=[])])
for i,v in enumerate(values):write('alpha',keys[i],v)
write('alpha','k14','expired',True);write('beta','k15','foreign')
config=root/'config.json';config.write_text(json.dumps(dict(mode='auto',root=str(journals),project='alpha',as_of='2026-02-10T00:00:00.000000Z'))+'\n')
expected={'status':'accepted','response':{'results':[{'key':k,'status':'available' if i<14 else 'expired' if i==14 else 'missing','value':values[i] if i<14 else None} for i,k in enumerate(keys)],'action_authorized':False},'action_authorized':False}
(root/'expected.json').write_text(json.dumps(expected,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
profile={'mcpServers':{'ctxvyr':{'command':'/opt/pyvenv/bin/python','args':['-B','/mnt/data/ctxvyr-r54/guard.py',sys.executable,'-B','-m','ctxvyr_local_mcp','--config',str(config)]}}}
(root/'guarded-agent-profile.json').write_text(json.dumps(profile,indent=2)+'\n')
(root/'before.json').write_text(json.dumps({str(p.relative_to(journals)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(journals.rglob('*')) if p.is_file()},indent=2)+'\n')
