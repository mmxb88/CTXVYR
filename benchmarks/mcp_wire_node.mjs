// L16-D: separate Node.js wire client; no ACO client imports or MCP SDK.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';

const exe = resolve(process.env.ACO_WIRE_CLI);
const root = resolve(process.env.ACO_WIRE_ROOT);
const at = '2026-01-01T00:00:00.000000Z';
const req = (id, method, params = {}) => ({jsonrpc:'2.0', id, method, params});
const init = req('init','initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'node-wire-test',version:'1'}});
const ready = {jsonrpc:'2.0',method:'notifications/initialized'};
const call = (id,name,args={}) => req(id,'tools/call',{name,arguments:args});
const args = project => ['mcp','--root',root,'--project',project,'--source-epoch','wire-v1','--as-of',at];
const env = {PATH:process.env.PATH, PYTHONIOENCODING:'utf-8', PYTHONDONTWRITEBYTECODE:'1'};
const line = x => JSON.stringify(x)+'\n';
const digest = () => Object.fromEntries(readdirSync(root).sort().map(n=>[n,createHash('sha256').update(readFileSync(join(root,n))).digest('hex')]));
const original = digest();
function batch(frames,project='A') {
    const r = spawnSync(exe,args(project),{input:frames.map(line).join(''),encoding:'utf8',env,timeout:10000,maxBuffer:1048576});
    assert.ifError(r.error); assert.equal(r.status,0,r.stderr); assert.equal(r.stderr,'');
    return r.stdout.trimEnd().split('\n').filter(Boolean).map(JSON.parse);
}
function result(row,id) {
    assert.equal(row.jsonrpc,'2.0'); assert.equal(row.id,id); assert.ok(!('error' in row));
    return row.result;
}
function value(row,id) {
    const r=result(row,id); assert.equal(r.isError,false); assert.equal(r.content.length,1); assert.equal(r.content[0].type,'text');
    const v=JSON.parse(r.content[0].text); assert.equal(v.action_authorized,false); return v;
}
function error(row,id,code) {
    assert.equal(row.jsonrpc,'2.0'); assert.equal(row.id,id); assert.equal(row.error.code,code); assert.ok(!('result' in row));
}

test('live stdio negotiation and sequential request/response',async()=>{
    const p=spawn(exe,args('A'),{env,stdio:['pipe','pipe','pipe']});
    const lines=createInterface({input:p.stdout,crlfDelay:Infinity});
    const iter=lines[Symbol.asyncIterator](); let stderr=''; p.stderr.on('data',b=>stderr+=b);
    const closed=new Promise((ok,fail)=>{p.once('error',fail);p.once('close',(code,signal)=>ok({code,signal}));});
    const timer=setTimeout(()=>p.kill('SIGKILL'),10000);
    async function ask(frame) {p.stdin.write(line(frame)); const r=await iter.next(); assert.equal(r.done,false); return JSON.parse(r.value);}
    try {
        const hello=result(await ask(init),'init'); assert.equal(hello.protocolVersion,'2025-06-18'); assert.deepEqual(hello.capabilities,{tools:{}});
        p.stdin.write(line(ready)); assert.deepEqual(result(await ask(req(42,'ping')),42),{});
        const data=value(await ask(call('a','lookup',{keys:['goal']})),'a'); assert.equal(data.entries[0].value,'A objective');
        p.stdin.end(); assert.deepEqual(await closed,{code:0,signal:null}); assert.equal(stderr,'');
    } finally {clearTimeout(timer); lines.close(); if(p.exitCode===null && p.signalCode===null)p.kill();}
});

test('advertised tools and schemas',()=>{
    const rows=batch([init,ready,req(2,'tools/list')]); assert.equal(rows.length,2);
    const tools=result(rows[1],2).tools; assert.deepEqual(tools.map(t=>t.name).sort(),['audit','describe','inspect','lookup']);
    for(const t of tools){assert.equal(t.inputSchema.type,'object');assert.equal(t.inputSchema.additionalProperties,false);assert.equal(t.annotations.readOnlyHint,true);}
    const lookup=tools.find(t=>t.name==='lookup'); assert.deepEqual(lookup.inputSchema.required,['keys']);assert.equal(lookup.inputSchema.properties.keys.maxItems,32);
});

test('four tool results share project and checkpoint',()=>{
    const rows=batch([init,ready,call(1,'describe'),call(2,'lookup',{keys:['goal']}),call(3,'audit'),call(4,'inspect')]);assert.equal(rows.length,5);
    const views=rows.slice(1).map((r,i)=>value(r,i+1));
    for(const v of views){for(const k of ['project','checkpoint','cursor','as_of']) assert.deepEqual(v[k],views[0][k]);}
    assert.equal(views[0].project,'A');assert.equal(views[1].entries[0].value,'A objective');
});

test('lifecycle and invalid arguments return correlated errors',()=>{
    const rows=batch([req(1,'tools/list'),init,req(2,'tools/list'),ready,req(3,'not/a/method'),call(4,'lookup',{keys:['goal'],project:'B'}),call(5,'describe',{project:'B'}),req(6,'initialize',init.params),req(7,'ping')]);
    assert.equal(rows.length,8); error(rows[0],1,-32002); error(rows[2],2,-32002);error(rows[3],3,-32601);error(rows[4],4,-32602);error(rows[5],5,-32602);error(rows[6],6,-32600);assert.deepEqual(result(rows[7],7),{});
});

test('separate project sessions and unchanged source bytes',()=>{
    for(const p of ['A','B','A']){const rows=batch([init,ready,call(1,'lookup',{keys:['goal']})],p); const v=value(rows[1],1);assert.equal(v.project,p);assert.equal(v.entries[0].value,p+' objective');}
    assert.deepEqual(digest(),original);
});

test('oversized wire frame closes without processing trailing call',()=>{
    const frames=[init,ready,req(9,'ping',{padding:'x'.repeat(17000)}),req(10,'ping')];
    const rows=batch(frames);assert.equal(rows.length,1);assert.equal(result(rows[0],'init').protocolVersion,'2025-06-18');assert.deepEqual(digest(),original);
});
