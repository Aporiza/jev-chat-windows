// Optional browser smoke test. Run from the repository root with Playwright and Chrome.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict'),http=require('node:http'),path=require('node:path');
const child=spawn('python3',['-B','-u','-m','tests.browser_fixture',process.argv[2]||''],{stdio:['pipe','pipe','inherit']});
const key='sk-testfixture'+('t'.repeat(20)), errors=[];
async function config(p){
 await p.click('#settings');await p.selectOption('#provider','openai');await p.fill('#key',key);await p.check('#consent');
 await p.fill('#model','gpt-test');await p.click('#apply');
}
async function save(p){
 await p.locator('#stars button').nth(3).click();await p.check('#keep');
 const wait=p.waitForResponse(r=>r.url().endsWith('/api/ratings'));
 await p.click('#save');
 const resp=await wait;assert.equal(resp.status(),200,await resp.text());
 await p.waitForSelector('#answer',{state:'hidden'});
}
async function run(){
 const [a,g]=await new Promise((ok,fail)=>{
  // Python -u may flush the two ports in separate writes.
  const lines=require('node:readline').createInterface({input:child.stdout});
  lines.once('line',line=>{
   lines.close();
   if(!/^\d+ \d+$/.test(line))return fail(Error('invalid browser fixture ports'));
   ok(line.split(' '));
  });
  child.once('exit',()=>fail(Error('test service failed')));
 });
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const local='http://127.0.0.1:'+a+'/';
  const l=await browser.newPage({viewport:{width:1140,height:940}});
  const r=await browser.newPage({viewport:{width:375,height:840}});
  for(const p of [l,r]){p.setDefaultTimeout(4500);p.on('pageerror',e=>errors.push(e.message))}
  let calls=0;const otherCalls=[];
  await r.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url()),post=req.postData()||'';
   if(u.hostname==='api.openai.com'){
    assert.equal(req.headers().authorization,'Bearer '+key);
    assert.ok(!post.includes(key));calls++;
    return route.fulfill({json:{status:'completed',output:[{type:'message',content:[{type:'output_text',
     text:'["八点半门口见","明早七点半花摊入口见！","明早七点半花摊入口见！"]'}]}]}});
   }
   if(['api.deepseek.com','llm.example.net'].includes(u.hostname)){
    assert.equal(req.headers().authorization,'Bearer '+key);
    assert.ok(!post.includes(key)&&!req.headers()['x-jev-invite']);
    otherCalls.push(u.href);
    if(u.pathname.endsWith('/models'))return route.fulfill({json:{data:[{id:'custom/name:1'}]}});
    const payload=JSON.parse(post);
    assert.equal(payload.messages[0].role,'system');
    if(payload.messages[1].content==='QTB'){
     assert.match(payload.messages[0].content,/缩写/);
     return route.fulfill({json:{choices:[{message:{content:'["QTB 是什么呀？"]'}}]}});
    }
    return route.fulfill({json:{choices:[{message:{content:'["吃面吧！","要不试试米饭？"]'}}],usage:{prompt_tokens:30,completion_tokens:8}}});
   }
   assert.ok(!post.includes('llm.example.net'));
   assert.equal(u.hostname,'sample.trycloudflare.com');
   assert.ok(!post.includes(key)&&!req.headers().authorization);
   const response=await new Promise((ok,fail)=>{
    const q=http.request({host:'127.0.0.1',port:g,path:u.pathname,method:req.method(),headers:{
     Host:u.hostname,Origin:u.origin,'Content-Type':'application/json','Content-Length':Buffer.byteLength(post),
     'X-Jev-Invite':req.headers()['x-jev-invite']||''}},res=>{
     let buf=[];res.on('data',b=>buf.push(b));res.on('end',()=>ok({status:res.statusCode,
      contentType:res.headers['content-type'],body:Buffer.concat(buf)}))});
    q.on('error',fail);q.end(post);
   });await route.fulfill(response);
  });
  await l.goto(local);await l.waitForFunction(()=>document.querySelector('#provider').options.length>0);
  assert.equal(await l.locator('#relation').count(),1,'Missing relationship selector');
  await config(l);await l.selectOption('#relation','friend');
  await l.click('#openPrefs');await l.check('#learn');await l.click('#donePrefs');
  const msg='采访九点，彩排十点。；小林：采访几点？';
  await l.fill('#message',msg);await l.click('#generate');
  await l.waitForSelector('#candidateList .candidate');
  assert.equal(await l.locator('#candidateList .candidate').count(),2);
  assert.ok(!(await l.innerText('#candidateList')).includes('采访十点'));
  await l.locator('#stars button').first().click();
  await l.locator('#tags button').first().click();
  await l.fill('#note','只评价首选');
  await l.fill('#rewrite','针对首选的改写');
  await l.check('#keep');
  assert.ok(await l.isVisible('#contextBrief'));
  await l.setViewportSize({width:375,height:845});
  assert.ok(await l.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await l.setViewportSize({width:1140,height:940});
  await l.click('#contextBrief button');
  assert.ok(await l.isVisible('#evidence'));
  const alternate=l.locator('.candidate .pick').last();
  await alternate.click();await l.click('#no');
  assert.equal(await l.inputValue('#rewrite'),'针对首选的改写');
  await alternate.click();await l.click('#yes');
  await l.waitForFunction(()=>document.querySelector('#note').value==='');
  assert.equal(await l.inputValue('#rewrite'),'');
  assert.equal(await l.locator('#stars [aria-pressed=true],#tags [aria-pressed=true]').count(),0);
  assert.ok(!await l.isChecked('#keep'));
  await l.fill('#rewrite','朋友专用短句，谢谢你啦。');await l.check('#rememberEdit');
  let learns=0;
  l.on('request',req=>{if(req.url().endsWith('/api/learn'))learns++});
  // The server saved the rating, but the browser lost the first receipt.
  let payload;
  await l.route('**/api/ratings',async route=>{
   payload=route.request().postData();
   await route.fetch();
   await route.abort();
  },{times:1});
  await l.locator('#stars button').nth(3).click();await l.check('#keep');
  await l.click('#save');await l.waitForFunction(()=>!document.querySelector('#save').disabled);
  await l.evaluate(()=>{db.profiles=structuredClone(db.profiles)});
  const retry=l.waitForRequest(req=>req.url().endsWith('/api/ratings'));
  await save(l);
  assert.equal((await retry).postData(),payload);
  assert.equal(learns,1);
  const prefs=await l.evaluate(()=>JSON.stringify(localStorage));
  assert.ok(!prefs.includes(key)&&!prefs.includes('朋友专用短句'));
  await l.click('#openPrefs');assert.match(await l.innerText('#weights'),/朋友/);await l.click('#donePrefs');
  await l.selectOption('#relation','teacher');await l.fill('#message',msg);
  const sent=l.waitForRequest(q=>q.url().endsWith('/api/reply'));
  await l.click('#generate');assert.equal((await sent).postDataJSON().prefs??null,null);
  await l.waitForSelector('#answer');
  if(process.env.JEV_PREVIEW)await l.screenshot({path:path.join(process.env.JEV_PREVIEW,'coop-wide.png'),fullPage:true});
  await l.click('#adjust');await l.click('#yes');
  await l.waitForSelector('#answer',{state:'hidden'});
  assert.equal(await l.inputValue('#message'),msg);
  assert.equal(await l.isEditable('#message'),true);
  await l.fill('#message','请别再联系我了');await l.click('#generate');await l.waitForSelector('#answer');
  assert.match(await l.innerText('#reply'),/暂不回复/);await save(l);
  await r.goto('https://sample.trycloudflare.com/#'+'x'.repeat(38));await r.click('#join');
  await r.waitForFunction(()=>document.querySelector('#provider').options.length>0);
  assert.ok(await r.isHidden('#historyTab'));await config(r);
  await r.click('#scenario');await r.locator('#cases button').first().click();
  await r.check('#blind');await r.click('#generate');
  await r.waitForFunction(()=>document.activeElement?.parentElement?.id==='intents');
  await r.click('#intents [data-v=accept]');
  await r.click('#generate');await r.waitForSelector('.candidate');
  assert.ok(await r.isHidden('#decision'));assert.equal(calls,1);assert.ok(await r.isHidden('#copy'));assert.ok(await r.isHidden('#explain'));assert.ok(await r.isHidden('#contextBrief'));
  assert.equal(await r.locator('.candidate').count(),2);
  await r.locator('#stars button').first().click();
  for(const c of await r.locator('.candidate').all()){
   if((await c.innerText()).includes('八点半'))await c.locator('.bad').click();
   else {await c.locator('.good').click();await c.locator('.pick').click()}
  }
  assert.equal(await r.locator('#stars [aria-pressed=true]').count(),1);
  assert.ok(await r.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  if(process.env.JEV_PREVIEW)await r.screenshot({path:path.join(process.env.JEV_PREVIEW,'coop-small.png'),fullPage:true});
  await save(r);await l.click('#historyTab');
  await l.waitForFunction(()=>document.querySelectorAll('.record').length===3);
  assert.match(await l.innerText('#comparison'),/100%/);
  const all=await (await l.request.get(local+'api/records')).json();
  assert.equal(all[0].source,'remote');assert.deepEqual(all[0].study.usable,[false,true,true]);
  assert.equal(all[2].study.selected,2);assert.ok(!JSON.stringify(all).includes(key));
  await r.click('#settings');
  await r.selectOption('#provider','deepseek');
  assert.equal(await r.inputValue('#key'),'');assert.ok(!await r.isChecked('#consent'));
  await r.fill('#key',key);await r.check('#consent');await r.click('#fetch');
  await r.waitForFunction(()=>document.getElementById('model').value==='custom/name:1');
  await r.click('#apply');await r.fill('#message','中午吃什么');await r.click('#generate');
  await r.waitForSelector('.candidate');assert.match(await r.innerText('#candidateList'),/吃面/);await save(r);
  await r.click('#settings');await r.selectOption('#provider','custom_chat');
  assert.equal(await r.inputValue('#key'),'');
  await r.fill('#customBase','https://gateway.example.net/v1');await r.fill('#key',key);await r.check('#consent');
  await r.fill('#customBase','https://llm.example.net/v1');
  assert.equal(await r.inputValue('#key'),'');assert.ok(!await r.isChecked('#consent'));
  assert.match(await r.innerText('#keyPolicy'),/llm.example.net/);
  if(process.env.JEV_PREVIEW)await r.screenshot({path:path.join(process.env.JEV_PREVIEW,'remote-api.png')});
  await r.fill('#key',key);await r.check('#consent');await r.fill('#model','org/test:32b');await r.click('#apply');
  await r.fill('#message','中午吃什么');await r.click('#generate');await r.waitForSelector('.candidate');await save(r);
  assert.deepEqual(otherCalls,['https://api.deepseek.com/models','https://api.deepseek.com/chat/completions','https://llm.example.net/v1/chat/completions']);
  const saved=await (await l.request.get(local+'api/records')).json();
  assert.equal(saved[0].provider,'custom_chat');assert.equal(saved[1].provider,'deepseek');
  assert.equal(saved[0].input_tokens,30);assert.equal(calls,1);
  assert.ok(!JSON.stringify(saved).includes('llm.example.net')&&!JSON.stringify(saved).includes(key));
  await r.click('#openPrefs');await r.check('#learn');await r.click('#donePrefs');
  await r.fill('#message','QTB');await r.waitForSelector('#shortHelp');
  assert.ok(await r.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await r.click('#addContext');assert.equal(await r.inputValue('#message'),'\n对方：QTB');
  assert.equal(await r.locator('#message').evaluate(el=>el.selectionStart),0);
  await r.keyboard.type('Me: hello');assert.equal(await r.inputValue('#message'),'Me: hello\n对方：QTB');
  assert.ok(await r.isHidden('#shortHelp'));assert.equal(otherCalls.length,3);
  await r.fill('#message','OK');assert.ok(await r.isHidden('#shortHelp'));
  await r.fill('#message','QTB');await r.click('#generate');await r.waitForSelector('.candidate');
  assert.equal(otherCalls.length,4);await r.click('#reject');await r.waitForSelector('#rejectHelp');
  await r.locator('#tags button',{hasText:'过度追问'}).click();await save(r);
  const report=await (await l.request.get(local+'api/records')).json();
  assert.equal(report[0].feedback_used,false);assert.equal(report[0].study.selected,-1);
  assert.deepEqual(report[0].tags,['过度追问']);assert.equal(report[0].study.ranker,'dialogue-v3');
  await l.click('#refresh');await l.waitForFunction(()=>document.querySelectorAll('.record').length===6);
  await l.selectOption('#filterRanker','current');
  assert.match(await l.innerText('#comparison'),/都不合适 1 轮/);
  assert.match(await l.innerText('.choicesReport'),/主动选择 2 轮/);
  await l.selectOption('#filterRanker','legacy');assert.equal(await l.locator('.record').count(),0);
  assert.deepEqual(errors,[]);
  console.log('PASS desktop, guest, consent, isolation, rewrite, blind review, dashboard');
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e,errors);process.exitCode=1}).finally(()=>child.stdin.end());
