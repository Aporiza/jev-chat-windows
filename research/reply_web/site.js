'use strict';
const $=id=>document.getElementById(id);
const paths={
 bubble:'M21 11.5a9 9 0 0 1-12.8 8.2L3 21l1.3-5.2A9 9 0 1 1 21 11.5ZM8 12h.1m3.9 0h.1m3.9 0h.1',
 history:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
 sliders:'M3 7h3m4 0h11M3 17h10m4 0h4M6 7a2 2 0 1 0 4 0 2 2 0 0 0-4 0Zm7 10a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z',
 chart:'M4 20V10m7 10V4m7 16v-7',right:'m9 6 6 6-6 6',
 message:'M6 3h12q3 0 3 3v10q0 3-3 3H9l-6 3V6q0-3 3-3Zm2 6h8m-8 4h5',
 book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
 shuffle:'M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3q3 0 4-3m4-6q1-3 4-3h3m-3-3 3 3-3 3',
 pen:'M15 5l4 4M3 21l5-1L21 7q2-2-4-4L4 16Zm10-1h8',down:'m6 9 6 6 6-6',
 spark:'M10 4c1 6 2 7 8 8-6 1-7 2-8 9-1-7-2-8-8-9 6-1 7-2 8-8Zm9-2v6m-3-3h6m-3 11v5m-2.5-2.5h5',
 copy:'M9 8h10q2 0 2 2v10q0 2-2 2H9q-2 0-2-2V10q0-2 2-2Zm6-4H5q-2 0-2 2v10',
 star:'M12 2.6 15.1 9l7 1-5.05 4.9 1.2 7L12 18.6l-6.25 3.3 1.2-7L1.9 10l7-1Z',
 tune:'M4 4v6m0 4v6M12 4v11m0 4v1M20 4v1m0 4v11M2 12h4m4 5h4m4-10h4',
 check:'m4 12 5 5L20 6',lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2ZM8 10V7a4 4 0 1 1 8 0v3m-4 4v3',
 close:'m6 6 12 12M6 18 18 6',download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5'
};
function icon(name){
 const el=document.createElementNS('http://www.w3.org/2000/svg','svg');
 el.setAttribute('viewBox','0 0 24 24');el.setAttribute('aria-hidden','true');
 el.innerHTML='<path d="'+paths[name]+'" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round" stroke-linecap="round"/>';
 return el;
}
document.querySelectorAll('i[data-i]').forEach(i=>i.append(icon(i.dataset.i)));
function node(tag,text,cls){
 const el=document.createElement(tag);
 if(text!=null)el.textContent=text;
 if(cls)el.className=cls;
 return el;
}
let timer;
function toast(message){
 clearTimeout(timer);$('toast').textContent=message;$('toast').hidden=false;
 timer=setTimeout(()=>$('toast').hidden=true,3600);
}
function confirmAction(question){
 const win=$('confirm');$('confirmText').textContent=question;win.returnValue='no';
 $('yes').onclick=()=>win.close('yes');$('no').onclick=()=>win.close('no');
 win.showModal();$('no').focus();
 return new Promise(resolve=>win.onclose=()=>resolve(win.returnValue==='yes'));
}
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
const remote=location.hostname!=='127.0.0.1';
const randomId=()=>crypto.randomUUID();
let invite='',participant=randomId(),consented=!remote;
if(remote){
 const token=location.hash.slice(1);
 try{
  if(token)sessionStorage.setItem('jev.invite',token);
  invite=token||sessionStorage.getItem('jev.invite')||'';
  const saved=sessionStorage.getItem('jev.person');
  if(saved)participant=saved;else sessionStorage.setItem('jev.person',participant);
 }catch{invite=token}
 if(token)history.replaceState(null,'',location.pathname);
}
async function openAI(path,key,body){
 const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),90000);
 try{
  const resp=await fetch('https://api.openai.com/v1/'+path,{
    headers:{Authorization:'Bearer '+key,...(body?{'Content-Type':'application/json'}:{})},
    method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,
    credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',signal:ctrl.signal});
  if(!resp.ok)throw Error(({401:'密钥无效，请检查 API Key。',403:'请检查模型权限与网络地区。',429:'请求受限，请检查频率与余额。'})[resp.status]||'OpenAI 请求失败，请核对模型和权限。');
  return await resp.json();
 }catch(e){
  if(e instanceof TypeError||ctrl.signal.aborted)throw Error('浏览器无法直连 OpenAI，请检查网络，密钥不会经研究者转发。');
  throw e;
 }finally{clearTimeout(timer)}
}
async function direct(path,data,key){
 if(!consented||data.provider!=='openai'||!key)throw Error('请先接入 OpenAI。');
 if(path==='models'){
  const result=await openAI('models',key);
  return {models:result.data.map(m=>m.id).filter(m=>!m.includes(key)&&/^gpt-/i.test(m)).sort()};
 }
 if(path!=='reply')throw Error('不支持的接口。');
 const pre=await api('prepare',data);
 if(!pre.request)return pre;
 const started=performance.now();
 const response=await openAI('responses',key,pre.request);
 if(response.status!=='completed')throw Error('模型没有给出完整的回复。');
 const answer=response.output.filter(item=>item.type==='message').flatMap(item=>item.content)
                      .filter(part=>part.type==='output_text').map(part=>part.text).join('');
 if(!answer||answer.includes(key))throw Error('没有可展示的回复。');
 return api('finish',{...data,completion:{answer,latency_ms:Math.round(performance.now()-started),
   input_tokens:response.usage?.input_tokens??null,output_tokens:response.usage?.output_tokens??null}});
}
function cleanRequest(data,key){
 const raw=JSON.stringify(data);
 if(/sk-[a-z0-9_-]{12,}/i.test(raw)||(key&&raw.includes(key)))throw Error('填写内容疑似包含密钥，已取消发送。');
}
async function refreshRecords(){
 if(remote)return;
 try{db.rows=await api('records');paintSummary();refreshModels();historyPage()}
 catch(e){toast(e.message)}
}
function guidance(rows){
 const low=rows.filter(r=>r.score<=3);
 const advice={'事实错误':'核对时间、数量、说话人和未确认的承诺','答非所问':'复查上下文和意图识别','语气生硬':'增加亲切、口语化的候选','太正式':'减少不必要的客套和书面语','太啰嗦':'缩短候选并保留关键事实'};
 const counts=Object.keys(advice).map(t=>[t,low.filter(r=>r.tags.includes(t)).length]).filter(v=>v[1]).sort((a,b)=>b[1]-a[1]);
 const notes=low.filter(r=>r.note).length,people=new Set(rows.map(r=>r.participant)).size;
 let tip=counts.slice(0,2).map(([k,n])=>k+' '+n+' 条，'+advice[k]).join('。');
 return '下一轮建议　'+(tip||'积累带标签的低分样本，再判断改进重点。')+'  当前 '+people+' 个浏览器会话编号，'+low.length+' 条不超过 3 星，其中 '+notes+' 条附有意见。按标签计数，可重复。';
}

async function api(path,data,key=''){
 if(data)cleanRequest(data,key||config?.key);
 if(remote&&key)return direct(path,data,key);
 const headers={'Content-Type':'application/json'};
 if(remote)headers['X-Jev-Invite']=invite;
 else if(key)headers.Authorization='Bearer '+key;
 let response,out;
 try{
   response=await fetch('/api/'+path,{headers,method:data?'POST':'GET',body:data?JSON.stringify(data):undefined,
                                      cache:'no-store',redirect:'error',credentials:'omit'});
   out=await response.json();
 }catch{throw Error('连接本机服务失败，请检查网站是否仍在运行。')}
 if(!response.ok)throw Error(out.error||'请求未完成，请重试。');
 return out;
}
const dbName='jev.reply.style.v2';
let db={rows:[],learn:false,prefs:null,updates:0};
function load(){
 try{
  if(!remote){
   const v=JSON.parse(localStorage.getItem(dbName)||'null');
   if(v)db={...db,learn:v.learn,prefs:v.prefs,updates:v.updates};
  }
 }catch{toast('偏好仅在本页生效。')}
}
function commit(next){
 db=next;
 if(!remote){
  try{localStorage.setItem(dbName,JSON.stringify({learn:db.learn,prefs:db.prefs,updates:db.updates}))}
  catch{toast('浏览器未保存风格权重。')}
 }
 paintSummary();return true;
}
const modes={assist:'协同推荐',reply:'基础代拟',chat:'直接问答'};
let config=null,providers=[],cases=[],currentCase=null,requesting=false,trial=null,score=0;
const selected=new Set();
const average=rows=>rows.length?(rows.reduce((n,r)=>n+r.score,0)/rows.length).toFixed(2):'—';
function paintSummary(){
 $('total').textContent=db.rows.length;$('mean').textContent=average(db.rows.filter(r=>r.action==='reply'));
 $('learnState').textContent=db.learn?'学习中 · '+db.updates:'偏好学习';
}
function showConfig(){
 $('status').classList.toggle('ready',!!config);
 $('modelName').textContent=config?config.model:'OpenAI 待接入';
 $('modelName').title=config?providers.find(p=>p.id===config.provider).name+' / '+config.model:'';
}
function wipe(){
 $('key').type='password';$('key').value='';$('showKey').textContent='显示';$('consent').checked=false;
}
let lookup=0;
function switchProvider(keep=false){
 lookup++;wipe();
 const provider=$('provider').value,local=provider==='ollama';
 $('modelOptions').hidden=true;$('ids').replaceChildren();$('modelOptions').replaceChildren();
 $('fetch').disabled=false;$('cloud').hidden=local;$('base').textContent=providers.find(p=>p.id===provider).base;
 $('openaiHelp').hidden=provider!=='openai';
 $('keyPolicy').textContent=(remote?'密钥由浏览器直发 OpenAI。请用单独的、设有限额的项目密钥，勿使用他人的密钥。':'密钥经本机服务向所选服务商鉴权。')+'仅在本页临时使用，刷新后清除。生成时发送本轮消息、意图和时间限制，可能扣费。';
 $('model').value=keep?config.model:'';
 $('configMsg').textContent=local?'本机 Ollama 无需 API Key。可获取本机已安装模型。':provider==='openai'?'使用 OpenAI Responses API，选择支持文本生成的 GPT 模型。':'请使用支持 Chat Completions 的模型。';
 if(keep&&!local){$('key').value=config.key;$('consent').checked=true}
 if(local)fetchModels();
}
function openSettings(){
 if(!providers.length){toast('网站尚未就绪，请刷新。');return}
 $('provider').value=config?.provider||'openai';
 switchProvider(Boolean(config));$('config').showModal();
}
$('settings').onclick=openSettings;$('fix').onclick=openSettings;
$('config').addEventListener('close',()=>{lookup++;wipe()});
$('provider').onchange=()=>switchProvider();
$('showKey').onclick=()=>{
 const reveal=$('key').type==='password';$('key').type=reveal?'text':'password';
 $('showKey').textContent=reveal?'隐藏':'显示';
};
function access(){
 const provider=$('provider').value,local=provider==='ollama',key=local?'':$('key').value.trim();
 if(!local&&!/^[!-~]{1,2048}$/.test(key))throw Error('请填写所选服务商的有效 API Key。');
 if(!local&&!$('consent').checked)throw Error('请先确认密钥与消息的使用方式。');
 return {provider,key};
}
async function fetchModels(){
 const request=++lookup;
 try{
  const {provider,key}=access();
  $('fetch').disabled=true;$('configMsg').textContent='正在获取模型…';
  const {models}=await api('models',{provider},key);
  if(request!==lookup)return;
  if(!models.length)throw Error('没有找到可用模型。请检查服务，或手动输入模型 ID。');
  $('ids').replaceChildren(...models.map(m=>new Option(m,m)));
  $('modelOptions').replaceChildren(new Option('从列表中选择模型…',''),...models.map(m=>new Option(m,m)));
  $('modelOptions').hidden=false;
  if(!$('model').value&&provider==='openai'&&models.includes('gpt-6.3-astra'))$('model').value='gpt-6.3-astra';
  $('configMsg').textContent='已获取 '+models.length+' 个模型，请选择支持文本生成的模型。';
 }catch(e){if(request===lookup)$('configMsg').textContent=e.message}
 finally{if(request===lookup)$('fetch').disabled=false}
}
$('fetch').onclick=fetchModels;
$('modelOptions').onchange=()=>{if($('modelOptions').value)$('model').value=$('modelOptions').value};
$('apply').onclick=()=>{
 try{
   const {provider,key}=access(),model=$('model').value.trim();
   if(!/^[a-zA-Z0-9][a-zA-Z0-9_./:+-]{0,159}$/.test(model)||(key&&model.includes(key))||/^sk-/i.test(model))throw Error('请填写正确的模型 ID。');
   config={provider,key,model};showConfig();$('config').close();toast('已选择 '+model+'，生成时将调用此模型。');
 }catch(e){$('configMsg').textContent=e.message}
};
$('forget').onclick=()=>{config=null;showConfig();$('config').close();toast('已从本页清除模型配置和密钥。')};
window.addEventListener('pagehide',()=>{config=null;wipe();showConfig()});
let intent=null,deadline=null;
function updateInput(){
 $('counter').textContent=$('message').value.length+' / 4000';
 $('clearInput').hidden=!$('message').value;
 $('caseName').textContent=currentCase?currentCase.case_id+' · '+currentCase.title:'自由输入';
 $('decision').hidden=true;$('reserve').value='';intent=null;
 if(!trial)display('empty');
}
function fill(c){currentCase=c;$('message').value=c?c.dialogue:'';updateInput();$('message').focus()}
$('message').oninput=()=>{currentCase=null;updateInput()};
$('mode').onchange=()=>{
 $('message').placeholder=$('mode').value==='chat'?'输入你想问 AI 的问题…':'输入对方发来的消息，或从场景库中选择…';
 updateInput();
};
$('clearInput').onclick=()=>fill(null);
$('example').onclick=()=>{
 const options=cases.filter(c=>c!==currentCase);
 if(options.length)fill(options[Math.floor(Math.random()*options.length)]);
};
function showCases(){
 $('cases').replaceChildren();
 for(const c of cases.filter(c=>!$('category').value||c.category===$('category').value)){
  const b=node('button',c.title+' · '+c.case_id);
  b.append(node('small',c.dialogue));b.onclick=()=>{$('library').close();fill(c)};
  $('cases').append(b);
 }
 $('cases').scrollTop=0;
}
$('category').onchange=showCases;
$('scenario').onclick=()=>{showCases();$('library').showModal()};
function display(id){
 for(const name of ['empty','loading','answer','failure'])$(name).hidden=id!==name;
 $('reset').hidden=id!=='answer';$('copy').hidden=id!=='answer'||trial?.action!=='reply';
}
function lock(busy){
 requesting=busy;
 for(const k of ['message','scenario','clearInput','mode','example','reserve'])$(k).disabled=busy||!!trial;
 for(const k of ['settings','generate','reset','openPrefs','save','historyTab','summary'])$(k).disabled=busy;
 for(const b of $('intents').children)b.disabled=busy||!!trial;
 for(const k of ['note','keep'])$(k).disabled=busy||!trial;
 for(const k of ['tags','stars'])for(const b of $(k).children)b.disabled=busy;
 $('generate').querySelector('span').textContent=trial?'重新生成':'生成回复';
}
function choose(v){
 intent=v;
 for(const b of $('intents').children)b.setAttribute('aria-pressed',String(v===b.dataset.v));
 $('reserveLabel').hidden=v!=='accept'||deadline==null;
 if($('reserveLabel').hidden)$('reserve').value='';
}
for(const [id,label] of Object.entries({accept:'接受',decline:'婉拒',clarify:'先问清楚',wait:'暂不回复',auto:'暂不决定'})){
 const b=node('button',label);b.dataset.v=id;b.onclick=()=>choose(id);$('intents').append(b);
}
function ask(context){
 deadline=context.deadline;choose(null);$('decision').hidden=false;
 $('decisionHint').textContent=(deadline==null?'':'检测到日程限制 '+String(Math.floor(deadline/60)).padStart(2,'0')+':'+String(deadline%60).padStart(2,'0')+'，请核对。')+'选择意图后再点生成。当前尚未调用模型。';
}
function present(){
 $('reply').textContent=trial.reply;
 $('meta').textContent=[trial.called?trial.model:'本地判断',modes[trial.mode],trial.called?(trial.latency_ms/1000).toFixed(2)+' 秒':'未调用模型',
  trial.input_tokens!=null&&trial.output_tokens!=null?(trial.input_tokens+trial.output_tokens)+' tokens':''].filter(Boolean).join('  ·  ');
 $('explain').hidden=trial.mode!=='assist';$('explain').open=trial.action!=='reply';
 if(trial.mode==='assist'){
  const evidence=[...(trial.facts.length?['识别到 '+trial.facts.join('，')]:[]),...trial.reasons,
   ...(trial.candidate_count?['共 '+trial.candidate_count+' 条候选，过滤 '+trial.blocked.length+' 条。']:[]),
   ...trial.blocked.map(s=>'· '+s),'规则可能漏判，发送前请自行核对。'];
  $('evidence').textContent=evidence.join('\n');
 }
 display('answer');
}
function clearScores(){selected.clear();markTags();score=0;stars(0);$('note').value='';$('keep').checked=false}
function reset(){trial=null;clearScores();lock(false);fill(null);$('reply').textContent='';$('evidence').textContent=''}
$('reset').onclick=async()=>{if(await confirmAction('放弃这条未保存的回复和评分？'))reset()};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(trial.reply);toast('已复制回复')}
 catch{toast('浏览器不允许复制，请选中文字后手动复制。')}
};
async function generate(){
 if(requesting)return;
 const message=$('message').value.trim();
 if(!message){$('message').focus();toast('请先输入消息或选择场景。');return}
 if(!consented)return;
 if(!config){openSettings();return}
 if(!$('decision').hidden&&!intent){toast('请先选择本轮意图。');return}
 if(trial&&!await confirmAction('重新生成将替换这条未保存的回复，可能产生新的调用费用。'))return;
 const {provider,model,key}=config,mode=$('mode').value;
 const data={provider,model,message,mode};
 if(mode==='assist'){
   if(intent)data.intent=intent;
   if($('reserve').value)data.reserve=Number($('reserve').value);
   if(db.learn)data.prefs=db.prefs;
 }
 lock(true);display('loading');
 try{
  const result=await api('reply',data,key);
  if(result.decision){trial=null;display('empty');ask(result.decision);return}
  clearScores();
  trial={...result,id:randomId(),message,intent,reserve:data.reserve??null,caseId:currentCase?.case_id||'',personalized:mode==='assist'&&db.learn};
  present();
 }catch(e){
   if(trial){present();toast(e.message)}
   else{display('failure');$('failText').textContent=e.message}
 }finally{lock(false)}
}
$('generate').onclick=generate;
$('message').onkeydown=e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)&&!e.isComposing){e.preventDefault();generate()}};

const labels=['很差','较差','一般','较好','很好'];
function stars(active){
 [...$('stars').children].forEach((b,i)=>{
  b.classList.toggle('lit',i<active);b.classList.toggle('selected',i+1===score);
  b.setAttribute('aria-pressed',String(i+1===score));
 });
 $('ratingLabel').textContent=score?score+' / 5 分':'请选择分数';
}
function canRate(){
 if(!trial){toast('请先生成一条回复。');return false}return true;
}
labels.forEach((label,i)=>{
 const b=node('button');b.setAttribute('aria-label',(i+1)+' 星 '+label);
 b.append(icon('star'),node('span',label));b.onclick=()=>{if(canRate()){score=i+1;stars(score)}};
 b.onmouseenter=()=>{if(trial)stars(i+1)};b.onmouseleave=()=>stars(score);$('stars').append(b);
});
function markTags(){for(const b of $('tags').children)b.setAttribute('aria-pressed',String(selected.has(b.textContent)))}
for(const tag of ['切题准确','自然得体','像我说的','事实错误','太啰嗦','语气生硬','太正式','答非所问']){
 const b=node('button',tag);
 b.onclick=()=>{if(canRate()){if(selected.has(tag))selected.delete(tag);else selected.add(tag);markTags()}};
 $('tags').append(b);
}
function prefText(){
 const v=db.prefs||{brief:0,warm:0,formal:0};
 $('weights').textContent='已学习 '+db.updates+' 次。简洁 '+v.brief.toFixed(2)+'　亲切 '+v.warm.toFixed(2)+'　正式 '+v.formal.toFixed(2)+'。范围 −1 到 1，正数代表偏好此风格。';
}
$('openPrefs').onclick=()=>{$('learn').checked=db.learn;prefText();$('preference').showModal()};
$('donePrefs').onclick=()=>{if(commit({...db,learn:$('learn').checked}))$('preference').close()};
$('resetPrefs').onclick=async()=>{
 if(await confirmAction('重置全部风格偏好？评分记录会保留。')&&commit({...db,prefs:null,updates:0}))prefText()
};
$('save').onclick=async()=>{
 if(requesting||!canRate())return;
 if(!score){$('stars').firstChild.focus();toast('请先选择整体评分。');return}
 const tags=[...selected],note=$('note').value.trim();
 if(config?.key&&note.includes(config.key)){toast('请勿在备注中填写密钥。');return}
 const r=trial;
 if(!$('keep').checked){toast('请确认同意保存本轮评测数据。');return}
 const row={id:r.id,participant,provider:r.provider,model:r.model,mode:r.mode,
  version:r.version,case_id:r.caseId,intent:r.intent||'',reserve:r.reserve,called:r.called,action:r.action,
  latency_ms:r.latency_ms,input_tokens:r.input_tokens??null,output_tokens:r.output_tokens??null,
  candidates:r.candidate_count??1,blocked:r.blocked?.length||0,personalized:r.personalized,
  score,tags,note,message:r.message,reply:r.reply};
 let prefs=db.prefs,updates=db.updates;
 lock(true);
 try{
  if(db.learn&&r.features){
    prefs=await api('learn',{prefs,features:r.features,stars:score,tags});updates++;
  }
  row.feedback_used=updates>db.updates;
  const receipt=await api('ratings',row);
  if(receipt.id!==r.id)throw Error('未收到保存确认。');
  commit({rows:[{...row,...receipt},...db.rows],learn:db.learn,prefs,updates});
  reset();toast('已写入研究者电脑 · 回执 '+receipt.id.slice(0,8)+(row.feedback_used?' · 偏好已更新':''));
 }catch(e){toast(e.message)}finally{lock(false)}
};
let filtered=[],page=0;
const modelId=r=>r.provider+' / '+r.model;
function refreshModels(){
 const old=$('filterModel').value;
 const models=[...new Set(db.rows.map(modelId))];
 $('filterModel').replaceChildren(new Option('全部模型',''),...models.map(m=>new Option(m,m)));
 if(models.includes(old))$('filterModel').value=old;
}
function historyPage(){
 filtered=db.rows.filter(r=>(!$('filterModel').value||modelId(r)===$('filterModel').value)&&
                           (!$('filterMode').value||r.mode===$('filterMode').value));
 const count=filtered.length;
 $('csv').disabled=$('json').disabled=!count;$('deleteAll').disabled=!db.rows.length;
 const answers=filtered.filter(r=>r.action==='reply');
 const n=answers.length,wait=filtered.filter(r=>r.action==='wait').length;
 $('totals').textContent='共 '+count+' 条　·　模型回复 '+n+' 条，均分 '+average(answers)+'　·　本地静默 '+wait+' 条　·　无可用候选 '+(count-n-wait)+' 条';
 $('plan').textContent=guidance(answers);
 $('bars').replaceChildren();
 if(n)for(let i=5;i>=1;i--){
   const n=answers.filter(r=>r.score===i).length;
   const bar=node('div',i+' 星 · '+n+' 条'),meter=node('meter');
   meter.max=answers.length;meter.value=n;meter.setAttribute('aria-label',i+' 星 '+n+' 条');
   bar.append(meter);$('bars').append(bar);
 }
 $('records').replaceChildren();
 if(!count)$('records').append(node('p','暂无评分记录。保存第一条评分后就能在这里查看。','noData'));
 const last=Math.max(0,Math.ceil(count/10)-1);page=Math.min(last,page);
 $('pages').hidden=count<=10;$('page').textContent=(page+1)+' / '+(last+1);$('prev').disabled=!page;$('next').disabled=page===last;
 for(const r of filtered.slice(page*10,page*10+10)){
   const item=node('article',null,'record'),head=node('div',null,'line');
   const del=node('button','删除','quiet danger');
   del.onclick=async()=>{
     if(!await confirmAction('删除这条评分？已学到的偏好可在偏好学习中重置。'))return;
     try{await api('delete',{id:r.id});await refreshRecords()}catch(e){toast(e.message)}
   };
   head.append(node('strong','★ '+r.score+' / 5　'+modes[r.mode]),del);
   item.append(head,node('div',[new Date(r.time).toLocaleString('zh-CN'),modelId(r),r.called?r.latency_ms+' ms':'本地判断',r.case_id,r.source==='remote'?'远程':'本机',r.participant.slice(0,8),r.id.slice(0,8)].filter(Boolean).join('　·　'),'meta'));
   if(r.message)item.append(node('p','消息　'+r.message),node('p','回复　'+r.reply));
   else item.append(node('small','本轮未保存正文'));
   if(r.tags.length)item.append(node('p',r.tags.join('　')));
   if(r.note)item.append(node('p','备注　'+r.note));
   $('records').append(item);
 }
}
function switchTab(isHistory){
 $('history').hidden=!isHistory;$('test').hidden=isHistory;
 for(const [id,active] of [['testTab',!isHistory],['historyTab',isHistory]]){
  $(id).classList.toggle('active',active);$(id).setAttribute('aria-current',active?'page':'false');
 }
 if(isHistory){page=0;refreshRecords()}
 window.scrollTo(0,0);
}
$('historyTab').onclick=$('summary').onclick=()=>switchTab(true);$('testTab').onclick=()=>switchTab(false);
$('filterModel').onchange=$('filterMode').onchange=()=>{page=0;historyPage()};
$('prev').onclick=()=>{page--;historyPage()};$('next').onclick=()=>{page++;historyPage()};
$('refresh').onclick=refreshRecords;
$('deleteAll').onclick=async()=>{
 if(!await confirmAction('永久删除服务器上的所有参与者记录和本机学习权重？'))return;
 try{await api('delete',{id:'all'});commit({rows:[],prefs:null,updates:0,learn:false});await refreshRecords()}catch(e){toast(e.message)}
};
function download(kind){
 let text=JSON.stringify(filtered,null,2);
 if(kind==='csv'){
   const header=[...new Set(filtered.flatMap(r=>Object.keys(r)))];
   const field=v=>{
    const s=Array.isArray(v)?v.join('|'):String(v??'');
    return '"'+(/^[\s\u0000-\u001f]*[=@+\-]/.test(s)?"'":'')+s.replaceAll('"','""')+'"';
   };
   text='\ufeff'+[header.join(','),...filtered.map(r=>header.map(k=>field(r[k])).join(','))].join('\r\n');
 }
 const link=node('a');link.href=URL.createObjectURL(new Blob([text],{type:kind==='csv'?'text/csv;charset=utf-8':'application/json'}));
 link.download='Jev-Lab-'+new Date().toISOString().slice(0,10)+'.'+kind;
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2500);
}
$('csv').onclick=()=>download('csv');$('json').onclick=()=>download('json');
async function init(){
 if(remote){
   $('historyTab').hidden=$('summary').hidden=true;
   $('infoTitle').textContent='参与回复评测';
   $('join').onclick=()=>{consented=true;$('information').close()};
   $('leave').onclick=()=>{document.body.replaceChildren(node('p','已退出，未提交数据。'))};
   $('information').oncancel=e=>e.preventDefault();
   $('information').showModal();
 }else await refreshRecords();
 load();paintSummary();stars(0);markTags();lock(false);
 try{
  [providers,cases]=await Promise.all([api('providers'),api('scenarios')]);
  for(const p of providers)$('provider').add(new Option(p.name,p.id));
  for(const cat of new Set(cases.map(c=>c.category)))$('category').add(new Option(cat,cat));

 }catch(e){if(!providers.length){$('modelName').textContent='链接无效';$('infoTitle').textContent='请重新打开完整邀请链接';toast(e.message)}}
 showConfig();
}
init();
