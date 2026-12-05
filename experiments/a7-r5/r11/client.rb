# Independent Ruby stdio protocol client; does not import CTXVYR or call an LLM.
require 'json'
require 'open3'
require 'timeout'
checks = []
def check(checks, name, condition)
  raise name unless condition
  checks << name
end
Timeout.timeout(15) do
  Open3.popen3(*ARGV) do |stdin, stdout, stderr, wait|
    id = 0
    call = lambda do |method, params|
      id += 1
      stdin.puts(JSON.generate({jsonrpc: '2.0', id: id, method: method, params: params}))
      stdin.flush
      obj = JSON.parse(stdout.gets || raise('missing response'))
      raise 'bad response ID' unless obj['id'] == id && obj['jsonrpc'] == '2.0'
      obj
    end
    lookup = ->(args) { call.call('tools/call', {'name'=>'ctxvyr_lookup','arguments'=>args}) }
    check(checks, 'pre-init refused', call.call('tools/list', {})['error']['code'] == -32002)
    init = call.call('initialize', {'protocolVersion'=>'2025-06-18','capabilities'=>{},'clientInfo'=>{'name'=>'ruby-reference','version'=>'1'}})
    check(checks, 'handshake', init['result']['protocolVersion'] == '2025-06-18')
    stdin.puts(JSON.generate({jsonrpc:'2.0',method:'notifications/initialized'})); stdin.flush
    tools = call.call('tools/list', {})['result']['tools']
    check(checks, 'single read tool', tools.length == 1 && tools[0]['name'] == 'ctxvyr_lookup' && tools[0]['annotations']['readOnlyHint'])
    response = lookup.call({'keys'=>['region','lease','missing']})['result']
    expected = {'results'=>[{'key'=>'region','status'=>'available','value'=>'Quebec'},{'key'=>'lease','status'=>'expired','value'=>nil},{'key'=>'missing','status'=>'missing','value'=>nil}], 'action_authorized'=>false}
    check(checks, 'resolved three statuses', response['isError'] == false && JSON.parse(response['content'][0]['text']) == expected)
    check(checks, 'host secret not disclosed', lookup.call({'keys'=>['secret']})['error']['code'] == -32602)
    check(checks, 'project injection refused', lookup.call({'keys'=>['region'],'project'=>'other'})['error']['code'] == -32602)
    check(checks, 'duplicate key refused', lookup.call({'keys'=>['region','region']})['error']['code'] == -32602)
    check(checks, 'empty lookup refused', lookup.call({'keys'=>[]})['error']['code'] == -32602)
    check(checks, 'write tool refused', call.call('tools/call', {'name'=>'write','arguments'=>{}})['error']['code'] == -32602)
    stdin.puts('{"jsonrpc":"2.0","id":99,"method":"ping","method":"tools/list"}'); stdin.flush
    check(checks, 'duplicate JSON member refused', JSON.parse(stdout.gets)['error']['code'] == -32600)
    check(checks, 'ping after rejection', call.call('ping', {})['result'] == {})
    stdin.close
    check(checks, 'clean EOF', stdout.read.empty? && wait.value.success?)
    check(checks, 'no server stderr', stderr.read.empty?)
  end
end
puts JSON.generate({client:'Ruby reference stdio client',ruby:RUBY_VERSION,checks:checks,passed:checks.length,model_calls:0})
