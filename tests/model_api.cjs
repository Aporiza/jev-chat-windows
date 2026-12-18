'use strict';
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const file=path.resolve(process.argv[2]||'research/reply_web','model_api.js');
assert.ok(fs.existsSync(file),'model transport missing');
const api=require(file);
const origin='https://lab.example.com',key='dummy-test-token-1234';
const custom={id:'custom_chat',protocol:'chat',name:'自定义',base:''};
const target=(base,provider=custom,auth='auto',exact=false)=>api.target(provider,base,auth,exact,origin);
for(const bad of ['http://a.org','https://user:pass@open.ai','https://a.org/?api_key=x','https://a.org/#k',
 'https://127.0.0.1','https://[::1]','https://192.168.0.1','https://localhost:8765','https://a.local',
 'https://lab.example.com/ratings','javascript:void(0)','https://a.org/v1/sk-proj-123456789012345']){
 assert.throws(()=>target(bad),bad);
}
for(const id of ['@cf/org/chat','org/model@2025-01-01','custom:32b','自定义-v1'])assert.ok(api.validModel(id),id);
for(const id of ['\n','sk-123-secret','model?key=token','https://myhost/model'])assert.ok(!api.validModel(id),id);
const calls=[];
let result;
async function fetcher(url,opts){
 calls.push({url,opts});
 assert.equal(opts.redirect,'error');assert.equal(opts.credentials,'omit');
 assert.equal(opts.referrerPolicy,'no-referrer');
 assert.ok(!url.includes(key)&&!String(opts.body).includes(key));
 assert.equal(opts.headers['X-Jev-Invite'],undefined);
 return {ok:true,json:async()=>result};
}
const ask=(t,model='alias',send=fetcher)=>api.complete(t,key,model,{model},send);
(async()=>{
 const ds=target('',{id:'deepseek',name:'DeepSeek 官网',protocol:'chat',base:'https://api.deepseek.com'});
 result={data:[{id:'org/llm-v2:free'},{id:key},{id:'org/llm-v2:free'},{id:'deepseek-flash'}]};
 assert.deepEqual((await api.models(ds,key,fetcher)).models,['deepseek-flash','org/llm-v2:free']);
 assert.equal(calls.at(-1).url,'https://api.deepseek.com/models');
 result={choices:[{message:{content:'你好',reasoning_content:'不要显示'}}],usage:{prompt_tokens:12,completion_tokens:3}};
 const first=await ask(ds);
 assert.equal(first.answer,'你好');assert.equal(first.input_tokens,12);assert.equal(first.output_tokens,3);
 assert.equal(calls.at(-1).url,'https://api.deepseek.com/chat/completions');
 assert.equal(calls.at(-1).opts.headers.Authorization,'Bearer '+key);
 await ask(target('https://example.org/openai/v1/chat/completions/'));
 assert.equal(calls.at(-1).url,'https://example.org/openai/v1/chat/completions');
 const exact=target('https://gateway.example.org/private/completions',custom,'api-key',true);
 await ask(exact);
 assert.equal(calls.at(-1).url,'https://gateway.example.org/private/completions');
 assert.equal(calls.at(-1).opts.headers['api-key'],key);
 assert.ok(!calls.at(-1).opts.headers.Authorization);
 await assert.rejects(api.models(exact,key,fetcher));
 const protocol=(name,base)=>target(base,{id:'custom_'+name,name,protocol:name,base:''});
 result={status:'completed',output:[{type:'message',content:[{type:'output_text',text:'response'}]}]};
 assert.equal((await ask(protocol('responses','https://host.example/v1'))).answer,'response');
 assert.equal(calls.at(-1).url,'https://host.example/v1/responses');
 result={content:[{type:'thinking',thinking:'hidden'},{type:'text',text:'claude'}],usage:{input_tokens:15,output_tokens:1}};
 assert.equal((await ask(protocol('anthropic','https://host.example/v1'))).answer,'claude');
 assert.equal(calls.at(-1).url,'https://host.example/v1/messages');
 assert.equal(calls.at(-1).opts.headers['x-api-key'],key);
 result={candidates:[{content:{parts:[{text:'hidden',thought:true},{text:'Gemini'}]}}],usageMetadata:{promptTokenCount:5,candidatesTokenCount:1}};
 assert.equal((await ask(protocol('gemini','https://host.example/v1beta'),'models/gemini-custom')).answer,'Gemini');
 assert.equal(calls.at(-1).url,'https://host.example/v1beta/models/gemini-custom:generateContent');
 assert.equal(calls.at(-1).opts.headers['x-goog-api-key'],key);
 result={choices:[{message:{content:key}}]};await assert.rejects(ask(ds));
 result={choices:[{message:{content:'截断'},finish_reason:'length'}]};await assert.rejects(ask(ds));
 await assert.rejects(ask(ds,'model',async()=>{throw TypeError('bad network')}),/DeepSeek.*跨域/);
 await assert.rejects(ask(ds,'model',async()=>({ok:false,status:401})),/DeepSeek.*401/);
 console.log('Multi-provider requests, restricted targets, errors and content normalization passed');
})().catch(e=>{console.error(e);process.exitCode=1});
