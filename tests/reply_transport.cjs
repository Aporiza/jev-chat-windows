// Pure transport unit test. No browser, credentials, credentials file or live network.
const fs=require('node:fs'), assert=require('node:assert/strict');
const root=require('node:path').resolve(process.argv[2]||'research/reply_web');
const js=fs.readFileSync(root+'/site.js','utf8');
const lib=require(root+'/model_api.js');
const fns=js.slice(js.indexOf('async function direct('),js.indexOf("const dbName="));
const key='test-value-not-a-real-key';
const invite='fake-test-invitation';
const calls=[];
async function stub(path,opts){
 calls.push(path);
 const result=json=>({ok:true,json:async()=>json});
 if(path.startsWith('https://api.openai.com/v1/')){
  assert.equal(opts.headers.Authorization,'Bearer '+key);
  assert.equal(opts.redirect,'error');
  assert(!JSON.stringify(opts).includes(invite));
  if(path.endsWith('/models'))return result({data:[{id:'gpt-example'}]});
  assert.equal(JSON.parse(opts.body).store,false);
  return result({status:'completed',output:[{type:'message',content:[{type:'output_text',text:'早安'}]}]});
 }
 assert(!JSON.stringify(opts).includes(key));
 assert.equal(opts.headers['X-Jev-Invite'],invite);
 if(path==='/api/prepare')return result({request:{store:false,input:'早上好'}});
 if(path==='/api/finish')return result({reply:JSON.parse(opts.body).completion.answer});
 if(path==='/api/ratings')return result({id:'receipt'});
 throw Error('Unexpected request');
}
const target=lib.target({id:'openai',protocol:'responses',base:'https://api.openai.com/v1',name:'OpenAI'},'','auto',false,'https://lab.example.org');
const adapter={...lib,models:(t,k)=>lib.models(t,k,stub),complete:(t,k,m,b)=>lib.complete(t,k,m,b,stub)};
const api=new Function('fetch','remote','invite','config','consented','ModelAPI',fns+'\nreturn api;')(stub,true,invite,{key,target},true,adapter);
(async()=>{
 const data={provider:'openai',model:'gpt-example',message:'早上好'};
 assert.deepEqual(await api('models',{provider:'openai'},key),{models:['gpt-example']});
 assert.equal((await api('reply',data,key)).reply,'早安');
 await assert.rejects(api('reply',{...data,provider:'deepseek'},key),/核对/);
 await api('ratings',{note:'测试'});
 await assert.rejects(api('ratings',{note:key}));
 assert.deepEqual(calls,['https://api.openai.com/v1/models','/api/prepare','https://api.openai.com/v1/responses','/api/finish','/api/ratings']);
 console.log('Guest auth isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1});
