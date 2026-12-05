"""Test only the new onboarding code, without launching a model or agent."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from ctxvyr_router import ReadOnlyClient

source, bridge = map(Path, sys.argv[1:])
root = Path.cwd() / 'demo with spaces'
cmd = [sys.executable, '-I', '-B', str(source), str(root), str(bridge)]
subprocess.run(cmd, check=True, capture_output=True, timeout=10)
vs = json.loads((root/'mcp.vscode.example.json').read_text())['servers']['ctxvyr_demo']
co = json.loads((root/'mcp.copilot.example.json').read_text())['mcpServers']['ctxvyr_demo']
assert vs == co
assert vs['command'] == str(Path(sys.executable).absolute())
assert vs['args'] == ['-I','-B', str(bridge.resolve()), str(root/'journals'), 'demo','2026-02-10T00:00:00.000000Z','region','lease','missing']
assert vs['type'] == 'stdio'
assert set(vs) == {'type','command','args'}
def hashes():
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
before = hashes()
client = ReadOnlyClient(root/'journals','demo')
assert client.direct('2026-02-10T00:00:00.000000Z',['region','lease','missing'])['response'] == {'results':[{'key':'region','status':'available','value':'Quebec'},{'key':'lease','status':'expired','value':None},{'key':'missing','status':'missing','value':None}],'action_authorized':False}
assert subprocess.run(cmd, capture_output=True, timeout=10).returncode != 0
assert before == hashes()
print(json.dumps({'configuration_formats':2,'argument_binding_verified':True,'synthetic_lookup_correct':True,'existing_directory_refused':True,'files_unchanged':True,'external_agents_launched':0,'model_calls':0}))
