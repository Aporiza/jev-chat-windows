// Pure transport unit test. No browser, credentials, credentials file or live network.
const fs=require('node:fs'), assert=require('node:assert/strict');
const js=fs.readFileSync(require('node:path').join(__dirname,'../research/reply_web/site.js'),'utf8');
const fns=js.slice(js.indexOf('async function openAI('),js.indexOf("const dbName="));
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
const api=new Function('fetch','remote','invite','config','consented',fns+'\nreturn api;')(stub,true,invite,{key},true);
(async()=>{
 const data={provider:'openai',model:'gpt-example',message:'早上好'};
 assert.deepEqual(await api('models',{provider:'openai'},key),{models:['gpt-example']});
 assert.equal((await api('reply',data,key)).reply,'早安');
 await api('ratings',{note:'测试'});
 await assert.rejects(api('ratings',{note:key}));
 assert.deepEqual(calls,['https://api.openai.com/v1/models','/api/prepare','https://api.openai.com/v1/responses','/api/finish','/api/ratings']);
 console.log('Guest auth isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1});
