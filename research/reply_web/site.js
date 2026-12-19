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
async function direct(path,data,key,target){
 if(!consented||!key||!target||target.provider!==data.provider)throw Error('请核对所选服务商和密钥。');
 if(path==='models')return ModelAPI.models(target,key);
 if(path!=='reply')throw Error('不支持的接口。');
 const pre=await api('prepare',data);
 if(!pre.request)return pre;
 const completion=await ModelAPI.complete(target,key,data.model,pre.request);
 return api('finish',{...data,completion});
}
function cleanRequest(data,key){
 const raw=JSON.stringify(data);
 if(ModelAPI.secret.test(raw)||(key&&raw.includes(key)))throw Error('填写内容疑似包含密钥，已取消发送。');
}
async function refreshRecords(){
 if(remote)return;
 try{db.rows=await api('records');paintSummary();refreshModels();historyPage()}
 catch(e){toast(e.message)}
}
function guidance(rows){
 const low=rows.filter(r=>r.score<=3);
 const advice={'事实错误':'核对时间、数量、说话人和未确认的承诺','答非所问':'复查上下文和意图识别','过度追问':'检查是否已有足够信息直接回应','缺少建议':'先给可选方案，减少空泛反问','语气生硬':'增加亲切、口语化的候选','太正式':'减少不必要的客套和书面语','太啰嗦':'缩短候选并保留关键事实'};
 const counts=Object.keys(advice).map(t=>[t,low.filter(r=>r.tags.includes(t)).length]).filter(v=>v[1]).sort((a,b)=>b[1]-a[1]);
 const notes=low.filter(r=>r.note).length,people=new Set(rows.map(r=>r.participant)).size;
 let tip=counts.slice(0,2).map(([k,n])=>k+' '+n+' 条，'+advice[k]).join('。');
 return '下一轮建议　'+(tip||'积累带标签的低分样本，再判断改进重点。')+'  当前 '+people+' 个浏览器会话编号，'+low.length+' 条不超过 3 星，其中 '+notes+' 条附有意见。按标签计数，可重复。';
}

async function api(path,data,key='',target=config?.target){
 if(data)cleanRequest(data,key||config?.key);
 if(remote&&key)return direct(path,data,key,target);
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
const dbName='jev.reply.context.v3';
let db={rows:[],learn:false,profiles:{},shareStyle:false},undo=null;
function load(){
 try{
  if(!remote){
   const v=JSON.parse(localStorage.getItem(dbName)||'null');
   if(v?.profiles&&typeof v.profiles==='object')db={...db,learn:v.learn===true,profiles:v.profiles,shareStyle:v.shareStyle===true};
  }
 }catch{toast('偏好仅在本页生效。')}
}
function commit(next){
 db=next;
 if(!remote){
  try{localStorage.setItem(dbName,JSON.stringify({learn:db.learn,profiles:db.profiles,shareStyle:db.shareStyle}))}
  catch{toast('浏览器未保存风格权重。')}
 }
 paintSummary();return true;
}
for(const [v,label] of Object.entries(Study.relations))$('relation').add(new Option(label,v));
const updateCount=()=>Object.values(db.profiles).reduce((n,p)=>n+p.updates,0);
const activeScope=()=>({relation:$('relation').value,intent:intent||'auto',message:$('message').value.trim()});
function coopUI(){
 const coop=$('mode').value==='assist';
 $('coopTools').hidden=$('controlLabel').hidden=!coop;
 $('shortHelp').hidden=!coop||!!currentCase||requesting||!!trial||!Study.shortCode($('message').value);
 if(!coop||!currentCase)$('blind').checked=false;
 $('blind').disabled=!coop||!currentCase||requesting||!!trial;
 $('blindHelp').textContent=!currentCase?'选择场景库中的虚构对话可开启盲评。':
   $('blind').checked?'评估原始候选，包含可能有误的回复。随机排序，隐藏首选。':'开启盲评可逐条标记候选是否能直接使用。';
 $('savePolicy').textContent=coop?'同意研究者接收并保存本轮消息、全部候选和排序、选择与改写、关系、评分、标签、意见及计时':
  '同意研究者接收并保存本轮消息、AI 回复、评分、标签、意见及计时';
}
$('blind').onchange=coopUI;
const modes={assist:'协同推荐',reply:'基础代拟',chat:'直接问答'};
let config=null,providers=[],cases=[],currentCase=null,requesting=false,trial=null,score=0;
const selected=new Set();
const average=rows=>rows.length?(rows.reduce((n,r)=>n+r.score,0)/rows.length).toFixed(2):'—';
function paintSummary(){
 $('total').textContent=db.rows.length;$('mean').textContent=average(db.rows.filter(r=>r.action==='reply'));
 $('learnState').textContent=db.learn?'学习中 · '+updateCount():'偏好学习';
}
function showConfig(){
 $('status').classList.toggle('ready',!!config);
 $('modelName').textContent=config?config.model:'模型待接入';
 $('modelName').title=config?(config.target?.host||providers.find(p=>p.id===config.provider).name)+' / '+config.model:'';
}
function wipe(){
 $('key').type='password';$('key').value='';$('showKey').textContent='显示';$('consent').checked=false;
}
let lookup=0,approvedTarget='';
function currentTarget(){
 const p=providers.find(p=>p.id===$('provider').value);
 return ModelAPI.target(p,$('customBase').value,$('authType').value,$('exact').checked);
}
function resetList(){
 lookup++;$('ids').replaceChildren();$('modelOptions').replaceChildren();$('modelOptions').hidden=true;
}
function showDestination(){
 const custom=!$('customFields').hidden;
 try{
  const t=currentTarget();
  $('base').textContent='请求地址　'+ModelAPI.endpoint(t,'MODEL_ID');
  $('keyPolicy').textContent='密钥仅在本页临时使用，浏览器直发 '+t.host+'。生成时会向该服务发送本轮消息、关系与意图等内容并可能扣费。请核对域名并使用限额密钥。';
  $('configMsg').textContent=t.exact?'已使用完整生成地址，请手动填入模型 ID。':'获取模型或直接输入文本模型 ID。服务商需允许浏览器跨域请求。';
  $('fetch').disabled=t.exact;
  $('key').disabled=$('consent').disabled=$('apply').disabled=false;
 }catch(e){
  $('base').textContent='';
  $('keyPolicy').textContent=custom?'请先填写你信任的 HTTPS 接口地址。请勿在地址中填写密钥。':'请选择密钥所属的服务商。';
  $('configMsg').textContent=custom&&$('customBase').value?e.message:'';
  $('fetch').disabled=$('key').disabled=$('consent').disabled=$('apply').disabled=true;
 }
}
function switchProvider(keep=false){
 resetList();wipe();approvedTarget='';
 const provider=$('provider').value,local=provider==='ollama',custom=remote&&provider.startsWith('custom_');
 $('customFields').hidden=!custom;
 $('customBase').value=custom&&keep?config.target.base:'';
 $('exact').checked=!!(custom&&keep&&config.target.exact);
 $('authType').value=custom&&keep?config.target.header:'auto';
 $('model').value=keep?config.model:'';
 $('cloud').hidden=local||!provider;
 $('openaiHelp').hidden=provider!=='openai';
 if(remote){
  showDestination();
 }else{
  $('fetch').disabled=false;
  $('base').textContent=providers.find(p=>p.id===provider).base;
  $('keyPolicy').textContent='密钥经本机服务向所选服务商鉴权。仅在本页临时使用，刷新后清除。生成时发送本轮消息、对话关系、意图及时间限制，另行开启时会加入风格提示，可能扣费。';
  $('configMsg').textContent=local?'本机 Ollama 无需 API Key。可获取本机已安装模型。':provider==='openai'?'使用 OpenAI Responses API，选择支持文本生成的模型。':'请使用支持 Chat Completions 的模型。';
 }
 if(keep&&!local){
  $('key').value=config.key;$('consent').checked=true;
  approvedTarget=JSON.stringify(config.target);
 }
 if(local)fetchModels();
}
function openSettings(){
 if(!providers.length){toast('网站尚未就绪，请刷新。');return}
 $('provider').value=config?.provider||(remote?'':'openai');
 switchProvider(Boolean(config));$('config').showModal();
}
$('settings').onclick=openSettings;$('fix').onclick=openSettings;
$('config').addEventListener('close',()=>{lookup++;wipe();approvedTarget='';$('customBase').value=''});
$('provider').onchange=()=>switchProvider();
$('customBase').oninput=$('exact').onchange=$('authType').onchange=()=>{
 resetList();wipe();approvedTarget='';$('model').value='';showDestination();
};
$('consent').onchange=()=>{
 if(remote)approvedTarget=$('consent').checked?JSON.stringify(currentTarget()):'';
};
$('key').oninput=()=>{
 resetList();
 $('consent').checked=false;
 approvedTarget='';
 $('fetch').disabled=remote&&$('exact').checked;
 $('configMsg').textContent='密钥已变更，请重新核对模型和授权。';
};
$('showKey').onclick=()=>{
 const reveal=$('key').type==='password';$('key').type=reveal?'text':'password';
 $('showKey').textContent=reveal?'隐藏':'显示';
};
function access(){
 const provider=$('provider').value,local=provider==='ollama',key=local?'':$('key').value.trim();
 if(!local&&!/^[!-~]{1,2048}$/.test(key))throw Error('请填写所选服务商的有效 API Key。');
 if(!local&&!$('consent').checked)throw Error('请先确认密钥与消息的使用方式。');
 const target=remote?currentTarget():null;
 if(remote&&approvedTarget!==JSON.stringify(target))throw Error('接收地址已更改，请重新核对。');
 return {provider,key,target};
}
async function fetchModels(){
 const request=++lookup;
 try{
  const {provider,key,target}=access();
  $('fetch').disabled=true;$('configMsg').textContent='正在获取模型…';
  const {models}=await api('models',{provider},key,target);
  if(request!==lookup)return;
  if(!models.length)throw Error('没有找到可用模型。请检查服务，或手动输入模型 ID。');
  $('ids').replaceChildren(...models.map(m=>new Option(m,m)));
  $('modelOptions').replaceChildren(new Option('从列表中选择模型…',''),...models.map(m=>new Option(m,m)));
  $('modelOptions').hidden=false;
  if(!$('model').value&&models.length===1)$('model').value=models[0];
  if(!$('model').value&&provider==='openai'&&models.includes('gpt-6.3-astra'))$('model').value='gpt-6.3-astra';
  $('configMsg').textContent='已获取 '+models.length+' 个模型，请选择支持文本生成的模型。';
 }catch(e){if(request===lookup)$('configMsg').textContent=e.message+(remote?' 也可手动填入模型 ID。':'')}
 finally{if(request===lookup)$('fetch').disabled=remote&&$('exact').checked}
}
$('fetch').onclick=fetchModels;
$('modelOptions').onchange=()=>{if($('modelOptions').value)$('model').value=$('modelOptions').value};
$('apply').onclick=()=>{
 try{
   const {provider,key,target}=access(),model=$('model').value.trim();
   if(!ModelAPI.validModel(model)||(key&&model.includes(key)))throw Error('请填写正确的模型 ID。');
   config={provider,key,model,target};showConfig();$('config').close();toast('已选择 '+model+'，生成时将调用此模型。');
 }catch(e){$('configMsg').textContent=e.message}
};
$('forget').onclick=()=>{config=null;showConfig();$('config').close();toast('已从本页清除模型配置和密钥。')};
window.addEventListener('pagehide',()=>{config=null;wipe();showConfig()});
let intent=null,deadline=null,startedAt=0,prompted=false;
function updateInput(){
 $('counter').textContent=$('message').value.length+' / 4000';
 $('clearInput').hidden=!$('message').value;
 $('caseName').textContent=currentCase?currentCase.case_id+' · '+currentCase.title:'自由输入';
 $('decision').hidden=true;$('reserve').value='';intent=null;startedAt=0;prompted=false;coopUI();
 if(!trial)display('empty');
}
function fill(c){currentCase=c;$('message').value=c?c.dialogue:'';updateInput();$('message').focus()}
$('message').oninput=()=>{currentCase=null;updateInput()};
$('mode').onchange=()=>{
 $('message').placeholder=$('mode').value==='chat'?'输入你想问 AI 的问题…':'输入对方发来的消息，或从场景库中选择…';
 updateInput();
};
$('clearInput').onclick=()=>fill(null);
$('addContext').onclick=()=>{
 const box=$('message');
 if(requesting||trial||currentCase||!Study.shortCode(box.value))return;
 box.value='\n对方：'+box.value.trim();
 updateInput();box.focus();box.setSelectionRange(0,0);
 toast('在第一行补充上一句，可用「我：」或「对方：」标明说话人。');
};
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
 $('adjust').hidden=id!=='answer'||trial?.mode!=='assist';
 $('reset').hidden=id!=='answer';$('copy').hidden=id!=='answer'||trial?.action!=='reply'||trial?.blind;
}
function lock(busy){
 requesting=busy;
 for(const k of ['message','scenario','clearInput','mode','example','reserve','relation'])$(k).disabled=busy||!!trial;
 for(const k of ['settings','generate','reset','adjust','openPrefs','save','historyTab','summary'])$(k).disabled=busy;
 for(const b of $('intents').children)b.disabled=busy||!!trial;
 coopUI();
 for(const k of ['note','keep','control','rewrite','reject','rememberEdit'])$(k).disabled=busy||!trial;
 for(const b of $('candidateList').querySelectorAll('button'))b.disabled=busy;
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
 prompted=true;deadline=context.deadline;choose(null);$('decision').hidden=false;
 $('decisionHint').textContent=(deadline==null?'':'检测到日程限制 '+String(Math.floor(deadline/60)).padStart(2,'0')+':'+String(deadline%60).padStart(2,'0')+'，请核对。')+'选择意图后再点生成。当前尚未调用模型。';
}
function syncChoices(){
 const r=trial;
 for(const box of $('candidateList').children){
  const i=Number(box.dataset.index),picked=r.chosen===i;
  box.classList.toggle('selected',picked);
  for(const b of box.querySelectorAll('button')){
   const on=b.className==='pick'?picked:r.usable[i]===(b.className==='good');
   b.setAttribute('aria-pressed',String(on));
   if(b.className==='pick')b.textContent=picked?'已选择':'我会用这句';
  }
 }
 $('reject').setAttribute('aria-pressed',String(r.chosen===-1));
 $('rejectHelp').hidden=r.blind||r.chosen!==-1;
 $('rememberLabel').hidden=!db.learn||!$('rewrite').value.trim()||r.blind||r.action!=='reply';
 $('copy').hidden=r.blind||r.action!=='reply'||r.chosen===-1;
}
$('rewrite').oninput=()=>{if(trial)syncChoices()};
async function selectChoice(index){
 const current=trial;
 if(!current||requesting)return;
 const next=current.chosen===index?null:index;
 const changed=(current.chosen??current.recommended)!==(next??current.recommended);
 // A blind score describes the entire set. Other scores belong to one answer.
 if(changed&&!current.blind){
  const dirty=score||selected.size||$('note').value||$('control').value||$('rewrite').value||$('keep').checked;
  if(dirty&&!await confirmAction('改选会清除上一条回复的评分、改写和提交授权。继续改选？'))return;
  if(trial!==current||requesting)return;
  clearScores();
 }
 current.chosen=next;
 if(current.blind&&next!=null&&next>=0){
  current.choices.forEach((c,i)=>{
   if(c.text===current.choices[next].text)current.usable[i]=true;
  });
 }
 syncChoices();
}
$('reject').onclick=()=>selectChoice(-1);
function renderChoices(){
 const r=trial;
 $('candidateList').replaceChildren();
 $('choiceHint').textContent=r.blind?'盲评 · 请判断每句能否原样使用，再选最想用的一句或「都不合适」。整体评价针对这组候选。':
  '可选择其他回复或改写。整体评价针对你的选择，未选时评价首选。';
 const seen=new Set();
 for(const i of r.displayOrder){
  const c=r.choices[i];
  if(seen.has(c.text))continue;
  seen.add(c.text);
  const box=node('div',null,'candidate'),actions=node('div',null,'actions');
  box.dataset.index=i;
  const label=r.blind?'候选 '+String.fromCharCode(64+seen.size):
   (r.recommended===i?'首选 · ':'备选 · ')+Study.strategies[c.strategy];
  box.append(node('b',label),node('p',c.text),actions);
  function grade(ok){
   r.choices.forEach((x,j)=>{if(x.text===c.text)r.usable[j]=ok});
   if(!ok&&r.chosen===i)r.chosen=null;
   syncChoices();
  }
  if(r.blind)for(const [cls,text] of [['good','可用'],['bad','不可用']]){
   const b=node('button',text,cls);b.onclick=()=>grade(cls==='good');actions.append(b);
  }
  const pick=node('button','我会用这句','pick');
  pick.onclick=()=>selectChoice(i);
  actions.append(pick);$('candidateList').append(box);
 }
 syncChoices();
}
function showContext(r){
 const box=$('contextBrief');
 box.replaceChildren();
 box.hidden=r.mode!=='assist'||r.blind;
 if(box.hidden)return;
 const proof=r.proof||[], concern=r.action!=='reply';
 const heading=node('div',null,'briefHeader');
 const led=node('b',concern?'先核对':'本轮依据');
 const count=r.candidate_count||0;
 const detail=count?'保留 '+(r.order?.length||0)+' / '+count+' 条':'暂无候选';
 heading.append(led,node('span',detail));
 const lines=[
  ...proof.filter(s=>/本轮依据|本机计算|未确认|歧义|请先核对/.test(s)),
  ...(r.reasons||[]),...proof,...(r.facts||[])
 ];
 const explanation=lines.find(Boolean)||'信息不足，发送前请先核对对话。';
 box.classList.toggle('check',concern);
 box.append(heading,node('p',explanation.replace(/^本轮依据 · /,'')));
 const link=node('button','查看核对详情','quiet');
 link.type='button';
 link.onclick=()=>{
  $('explain').open=true;
  $('explain').querySelector('summary').focus();
 };
 box.append(link);
}
function present(){
 showContext(trial);
 $('decision').hidden=true;
 const panel=trial.blind||!!trial.order?.length;
 $('reply').hidden=panel;$('choicePanel').hidden=!panel;
 $('reply').textContent=panel?'':trial.reply;
 $('meta').textContent=[trial.called?trial.model:'本地判断',modes[trial.mode],trial.called?(trial.latency_ms/1000).toFixed(2)+' 秒':'未调用模型',
  trial.input_tokens!=null&&trial.output_tokens!=null?(trial.input_tokens+trial.output_tokens)+' tokens':''].filter(Boolean).join('  ·  ');
 $('explain').hidden=trial.mode!=='assist'||trial.blind;$('explain').open=!trial.blind&&trial.action!=='reply';
 $('evidence').textContent='';
 if(trial.mode==='assist'&&!trial.blind){
  const evidence=[...(trial.proof?.length?trial.proof:trial.facts),...trial.reasons,
   ...(trial.candidate_count?['共 '+trial.candidate_count+' 条候选，过滤 '+trial.blocked.length+' 条。']:[]),
   ...trial.blocked.map(s=>'· '+s),'规则可能漏判，发送前请自行核对。'];
  $('evidence').textContent=[...new Set(evidence)].join('\n');
 }
 display('answer');
 if(panel)renderChoices();
}
function clearScores(){selected.clear();markTags();score=0;stars(0);$('note').value='';$('keep').checked=false;$('control').value='';$('rewrite').value='';$('rememberEdit').checked=false}
function reset(){$('contextBrief').replaceChildren();$('contextBrief').hidden=true;trial=null;clearScores();lock(false);fill(null);$('reply').textContent='';$('evidence').textContent='';$('candidateList').replaceChildren()}
$('adjust').onclick=async()=>{
 if(!trial||!await confirmAction('保留测试消息，重新核对意图或补充事实？未提交的候选和评分将清除。'))return;
 const c=currentCase,msg=trial.message,blind=trial.blind;
 reset();currentCase=c;$('message').value=msg;$('blind').checked=blind;
 updateInput();$('message').focus();$('message').setSelectionRange(msg.length,msg.length);
};
$('reset').onclick=async()=>{if(await confirmAction('放弃这条未保存的回复和评分？'))reset()};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText($('rewrite').value.trim()||trial.choices?.[trial.chosen]?.text||trial.reply);toast('已复制回复')}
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
   data.relation=$('relation').value;
   if(db.learn){
    const p=Study.lookup(db.profiles,activeScope());
    data.prefs=p.prefs;data.favored=p.favored;data.share_style=db.shareStyle;
   }
 }
 if(!startedAt||trial)startedAt=performance.now();
 lock(true);display('loading');
 try{
  const result=await api('reply',data,key);
  clearScores();
  if(result.decision){
   trial=null;
   $('candidateList').replaceChildren();
   display('empty');
   ask(result.decision);
   return;
  }
  const blind=!!(currentCase&&$('blind').checked&&result.choices?.length);
  trial={...result,id:randomId(),message,intent,reserve:data.reserve??null,caseId:currentCase?.case_id||'',
   personalized:mode==='assist'&&db.learn,relation:data.relation,blind,shareStyle:!!data.share_style,
   chosen:null,usable:blind?Array(result.choices.length).fill(null):[],displayOrder:Study.order(result,blind),
   prompted,start:startedAt};
  present();
 }catch(e){
   if(trial){present();toast(e.message)}
   else{display('failure');$('failText').textContent=e.message}
 }finally{
  lock(false);
  if(!trial&&!$('decision').hidden&&!intent)$('intents').firstElementChild?.focus();
 }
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
for(const tag of ['切题准确','自然得体','像我说的','事实错误','太啰嗦','语气生硬','太正式','答非所问','过度追问','缺少建议']){
 const b=node('button',tag);
 b.onclick=()=>{if(canRate()){if(selected.has(tag))selected.delete(tag);else selected.add(tag);markTags()}};
 $('tags').append(b);
}
function prefText(){
 const lines=Object.entries(db.profiles).map(([key,p])=>{
  const [relation,intent,scene]=key.split('/'),v=p.prefs;
  const fav=Study.lookup(db.profiles,{relation,intent},key).favored;
  return Study.relations[relation]+' · '+Study.intents[intent]+' · '+Study.scenes[scene]+' · '+p.updates+' 次\n简洁 '+v.brief.toFixed(2)+'　亲切 '+v.warm.toFixed(2)+'　正式 '+v.formal.toFixed(2)+(fav?'　偏好'+Study.strategies[fav]:'');
 });
 $('weights').textContent=lines.join('\n\n')||'尚未学习。保存评分后才会更新偏好，盲评不参与学习。';
 $('undoPref').disabled=!undo;
 $('shareStyle').disabled=!$('learn').checked;
 $('prefStorage').textContent=remote?'访客偏好仅在当前页面有效，刷新后清除。':'偏好保存在当前浏览器。撤销仅适用于本页最近一次学习。';
}
$('learn').onchange=prefText;
$('openPrefs').onclick=()=>{
 $('learn').checked=db.learn;$('shareStyle').checked=db.shareStyle;prefText();$('preference').showModal();
};
$('donePrefs').onclick=()=>{
 commit({...db,learn:$('learn').checked,shareStyle:$('learn').checked&&$('shareStyle').checked});
 if(trial)syncChoices();
 $('preference').close();
};
$('undoPref').onclick=()=>{
 if(undo){commit({...db,profiles:undo});undo=null;prefText()}
};
$('resetPrefs').onclick=async()=>{
 if(await confirmAction('重置全部风格偏好？评分记录会保留。')){
  undo=null;commit({...db,profiles:{}});prefText();
 }
};
function studyRecord(r){
 const choices=(r.choices||[]).map(({text,strategy,eligible})=>({text,strategy,eligible}));
 return {choices,...(r.ranker?{ranker:r.ranker}:{}),relation:r.relation,blind:r.blind,consent:true,prompted:r.prompted,share_style:r.shareStyle,
  order:r.displayOrder,recommended:r.recommended??null,baseline:r.baseline??null,selected:r.chosen,
  usable:[...r.usable],elapsed_ms:Math.round(performance.now()-r.start),edit:$('rewrite').value.trim(),
  control:Number($('control').value)||null};
}
async function feedback(r,s,tags){
 if(!s||!db.learn||s.blind||!r.features||s.selected===-1)return null;
 const {prefs}=Study.lookup(db.profiles,r);
 const rewrite=s.edit&&$('rememberEdit').checked;
 if(!rewrite&&(s.edit||tags.some(t=>['事实错误','答非所问','过度追问','缺少建议'].includes(t))))return null;
 const features=r.choices[s.selected??s.recommended].features;
 const next=await api('learn',rewrite?{prefs,rewrite:s.edit}:{prefs,features,stars:score,tags});
 return Study.update(db.profiles,r,s,next);
}
$('save').onclick=async()=>{
 if(requesting||!canRate())return;
 if(!score){$('stars').firstChild.focus();toast('请先选择整体评分。');return}
 const tags=[...selected],note=$('note').value.trim();
 const r=trial;
 if(r.blind&&(r.chosen==null||r.usable.includes(null))){
  toast('请评价每条候选，并选择一句或「都不合适」。');return;
 }
 if(!$('keep').checked){toast('请确认同意保存本轮评测数据。');return}
 let row={id:r.id,participant,provider:r.provider,model:r.model,mode:r.mode,
  version:r.version,case_id:r.caseId,intent:r.intent||'',reserve:r.reserve,called:r.called,action:r.action,
  latency_ms:r.latency_ms,input_tokens:r.input_tokens??null,output_tokens:r.output_tokens??null,
  candidates:r.candidate_count??1,blocked:r.blocked?.length||0,personalized:r.personalized,
  score,tags,note,message:r.message,reply:r.reply};
 if(r.version==='co-op-v2')row.study=studyRecord(r);
 lock(true);
 try{
  cleanRequest(row,config?.key);
  // Retry exactly the original payload if the receipt was lost. Do not learn twice.
  const signature=JSON.stringify({...row,study:row.study&&{...row.study,elapsed_ms:0}});
  if(r.pending?.signature!==signature){
   const previous=JSON.stringify(db.profiles);
   const profiles=await feedback(r,row.study,tags);
   row.feedback_used=!!profiles;
   r.pending={signature,row,profiles,previous,rememberEdit:$('rememberEdit').checked};
  }
  // Persist the same request after a lost receipt, even if the user reset preferences.
  // A retry must not overwrite newer preferences or re-enable learning.
  const applyFeedback=db.learn&&r.pending.previous===JSON.stringify(db.profiles)
   &&r.pending.rememberEdit===$('rememberEdit').checked;
  const profiles=applyFeedback?r.pending.profiles:null;
  row=r.pending.row;
  const receipt=await api('ratings',row);
  if(receipt.id!==r.id)throw Error('未收到保存确认。');
  if(profiles)undo=db.profiles;
  commit({...db,rows:[{...row,...receipt},...db.rows],profiles:profiles||db.profiles});
  reset();toast('已写入研究者电脑 · 回执 '+receipt.id.slice(0,8)+(profiles?' · 本场景偏好已更新':''));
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
 const version=$('filterRanker').value;
 filtered=db.rows.filter(r=>(!version||r.study&&(r.study.ranker==='dialogue-v3'?'current':'legacy')===version)&&(!$('filterModel').value||modelId(r)===$('filterModel').value)&&
                           (!$('filterMode').value||r.mode===$('filterMode').value));
 const count=filtered.length;
 $('csv').disabled=$('json').disabled=!count;$('deleteAll').disabled=!db.rows.length;
 const answers=filtered.filter(r=>r.action==='reply');
 const n=answers.length,wait=filtered.filter(r=>r.action==='wait').length;
 $('totals').textContent='共 '+count+' 条　·　模型回复 '+n+' 条，均分 '+average(answers)+'　·　本地静默 '+wait+' 条　·　无可用候选 '+(count-n-wait)+' 条';
 $('plan').textContent=guidance(answers);
 comparison(filtered);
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
   if(r.study)showStudy(item,r.study);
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
$('filterRanker').onchange=$('filterModel').onchange=$('filterMode').onchange=()=>{page=0;historyPage()};
$('prev').onclick=()=>{page--;historyPage()};$('next').onclick=()=>{page++;historyPage()};
$('refresh').onclick=refreshRecords;
$('deleteAll').onclick=async()=>{
 if(!await confirmAction('永久删除服务器上的所有参与者记录和本机学习权重？'))return;
 try{await api('delete',{id:'all'});undo=null;commit({rows:[],profiles:{},learn:false,shareStyle:false});await refreshRecords()}catch(e){toast(e.message)}
};
function download(kind){
 let text=JSON.stringify(filtered,null,2);
 if(kind==='csv'){
   const header=[...new Set(filtered.flatMap(r=>Object.keys(r)))];
   const field=v=>{
    const s=Array.isArray(v)?v.join('|'):v&&typeof v==='object'?JSON.stringify(v):String(v??'');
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
  if(remote)$('provider').add(new Option('请先选择密钥所属服务商',''));
  for(const p of providers)$('provider').add(new Option(p.name,p.id));
  for(const cat of new Set(cases.map(c=>c.category)))$('category').add(new Option(cat,cat));

 }catch(e){if(!providers.length){$('modelName').textContent='链接无效';$('infoTitle').textContent='请重新打开完整邀请链接';toast(e.message)}}
 showConfig();
}
init();

function showStudy(item,s){
 const details=node('details');
 const title=Study.relations[s.relation]+(s.ranker==='dialogue-v3'?' · 对话优化版':'')+' · '+(s.blind?'候选盲评':'协同推荐')+' · '+(s.elapsed_ms/1000).toFixed(1)+' 秒'+(s.prompted?' · 已询问意图':'');
 details.append(node('summary',title));
 const seen=new Set();
 for(const i of [...s.order,...s.choices.map((_,j)=>j)]){
  if(seen.has(i))continue;
  seen.add(i);
  const c=s.choices[i],flags=[Study.strategies[c.strategy],!c.eligible?'已过滤':'',s.baseline===i?'原排序首选':'',
    s.recommended===i?'新首选':'',s.selected===i?'本人选择':'',s.blind?(s.usable[i]?'可用':'不可用'):''];
  details.append(node('p',flags.filter(Boolean).join(' · ')+'　'+c.text));
 }
 if(s.selected===-1)details.append(node('p','本人选择了「都不合适」'));
 if(s.edit)details.append(node('p','本人改写　'+s.edit));
 if(s.control)details.append(node('p','控制感　'+s.control+' / 5'));
 item.append(details);
}
function comparison(rows){
 const box=$('comparison'),stats=Study.summary(rows);
 const samples=rows.filter(r=>r.study);
 box.hidden=!samples.length;box.replaceChildren();
 if(!samples.length)return;
 box.append(node('h2','同候选盲评'));
 const grid=node('div',null,'metricGrid');
 for(const [k,label] of [['coverage','至少一条可用'],['base','原排序首选可用'],['first','新排序首选可用']]){
  const value=stats[k],cell=node('div'),meter=node('meter');
  meter.max=stats.n||1;meter.value=value;meter.setAttribute('aria-label',label);
  cell.append(node('small',label),node('strong',stats.n?Math.round(value/stats.n*100)+'%':'—'),meter,node('small',value+' / '+stats.n+' 轮'));grid.append(cell);
 }
 box.append(grid);
 box.append(node('p',stats.n?'新排序胜 '+stats.win+' 轮，平 '+(stats.n-stats.win-stats.loss)+' 轮，负 '+stats.loss+
   ' 轮。选择都不合适 '+stats.none+' 轮。可用候选未排到首位 '+(stats.coverage-stats.first)+' 轮。':
   '选择场景库并勾选「候选盲评」，逐条标注可用性后即可比较。'));
 box.append(node('small','只统计已提交且题设要求回复或澄清的盲评轮次。两种排序共用本轮生成的候选，分数来自测试者。'));
 const groups=Study.choiceStats(samples);
 if(groups.current.n||groups.legacy.n){
  const report=node('div',null,'choicesReport');
  report.append(node('b','非盲评中的主动选择'));
  for(const [label,g] of [['对话优化版',groups.current],['未标记版本',groups.legacy]]){
   if(!g.n)continue;
   report.append(node('p',label+' · 展示 '+g.n+' 轮，其中只有一条候选 '+g.single+' 轮。主动选择 '+g.explicit+' 轮，选首句 '+g.first+' 轮，选备选 '+g.other+' 轮，都不合适 '+g.rejected+' 轮。'));
  }
  report.append(node('small','只统计已提交且展示过候选的非盲评。未点选的轮次不计入主动选择。可在上方按版本筛选。'));
  box.append(report);
 }
 const controls=samples.filter(r=>r.study.control!=null);
 const times=samples.map(r=>r.study.elapsed_ms).sort((a,b)=>a-b);
 const pct=p=>(times[Math.ceil(times.length*p)-1]/1000).toFixed(1)+' 秒';
 box.append(node('p','全部协同评测 '+samples.length+' 轮，询问意图 '+samples.filter(r=>r.study.prompted).length+
   ' 轮，改写 '+samples.filter(r=>r.study.edit).length+' 轮。生成至提交用时 P50 '+pct(.5)+'，P95 '+pct(.95)+
   '。控制感均分 '+(controls.length?(controls.reduce((v,r)=>v+r.study.control,0)/controls.length).toFixed(2):'—')+'（'+controls.length+' 轮）。'));
}
