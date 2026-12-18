'use strict';
// Pure functions shared by the page and offline tests. Profiles contain no example text.
const Study=(()=>{
 const strategies={direct:'直接回应',explain:'说明依据',clarify:'核实细节',empathy:'共情',
  listen:'邀请倾诉',support:'询问是否需要帮助',decline:'简短婉拒',thanks:'致谢回应',handoff:'确认交接',plain:'普通草稿'};
 const relations={general:'未指定',friend:'朋友',family:'家人',colleague:'同事',teacher:'老师'};
 const intents={auto:'自动',accept:'接受',decline:'婉拒',clarify:'先问清楚',wait:'等待'};
 const scenes={care:'情绪支持',schedule:'日程',general:'一般交流'};
 function scene(message=''){
  const t=message.trim().split(/[;；\n\r]+/).pop().slice(-150);
  if(/没过|难过|难受|好累|太累|累死|压力|失眠|伤心|失败|焦虑|崩溃|(?:很|好|有点|真|太)烦|心情不好|委屈|失落|丢了|弄丢|搞砸|被拒|失恋/.test(t)
     && !/不(?:太|再|怎么|觉得)?(?:难过|难受|累|伤心|烦|焦虑)|没有压力|没丢|不怕失败|[?？]|吗$/.test(t))return 'care';
  if(/几点|哪天|星期|周[一二三四五六日天几]|[0-9一二两三四五六七八九十]点|\d:\d|明天|改期|日程/.test(t))return 'schedule';
  return 'general';
 }
 const scope=r=>[r.relation,r.intent||'auto',scene(r.message)].join('/');
 function lookup(profiles,r,profileKey=scope(r)){
  const item=profiles[profileKey]||{prefs:null,updates:0,votes:{}};
  const rates=Object.entries(item.votes).map(([name,v])=>[name,(v.wins+1)/(v.seen+2)])
   .sort((a,b)=>b[1]-a[1]);
  const favored=rates.length&&rates[0][1]>.5&&rates[0][1]!==rates[1]?.[1]?rates[0][0]:null;
  return {...item,favored};
 }
 function update(profiles,r,s,prefs){
  const old=lookup(profiles,r),votes={...old.votes};
  const picked=r.choices[s.selected];
  if(picked?.eligible&&picked.strategy!=='plain'&&!s.edit){
   const shown=new Set(s.order.map(i=>r.choices[i]).filter(c=>c.eligible&&c.strategy!=='plain').map(c=>c.strategy));
   if(shown.size>1)for(const name of shown){
    const prev=votes[name]||{wins:0,seen:0};
    votes[name]={wins:prev.wins+Number(name===picked.strategy),seen:prev.seen+1};
   }
  }
  return {...profiles,[scope(r)]:{votes,prefs,updates:old.updates+1}};
 }
 function order(r,blind,random=Math.random){
  if(!blind)return [...(r.order||[])];
  const ids=r.choices.map((_,i)=>i);
  for(let i=ids.length-1;i>0;i--){
   const j=Math.floor(random()*(i+1));
   [ids[j],ids[i]]=[ids[i],ids[j]];
  }
  return ids;
 }
 function summary(rows){
  const list=rows.filter(r=>r.study?.blind&&['reply','clarify'].includes(r.task_action)).map(r=>r.study);
  const count=fn=>list.filter(fn).length;
  const metrics={n:list.length,coverage:count(s=>s.usable.some(Boolean)),none:count(s=>s.selected===-1)};
  for(const [k,f] of [['base','baseline'],['first','recommended']]){
   metrics[k]=count(s=>s[f]!=null&&s.usable[s[f]]);
  }
  const hit=(s,k)=>Number(s[k]!=null&&s.usable[s[k]]);
  metrics.win=count(s=>hit(s,'recommended')>hit(s,'baseline'));
  metrics.loss=count(s=>hit(s,'recommended')<hit(s,'baseline'));
  return metrics;
 }
 // Local hint only. Typing or editing a message never calls a model.
 function shortCode(message){
  const token=message.trim().replace(/[?？!！。~～.]+$/,'');
  return /^[a-z]{2,5}$/i.test(token)&&!(/^(ok(ay)?|thx|thanks?|hi|hello|hey|yo|bye|gn|gm|gg|lol|brb|ty|np|yyds|hh+|no|yes|what|why|how|sorry|good|test)$/i.test(token))&&
    (token.length===2||token.toUpperCase()===token||!/[aeiou]/i.test(token));
 }
 function choiceStats(rows){
  const counts=()=>({n:0,single:0,explicit:0,rejected:0,first:0,other:0});
  const groups={current:counts(),legacy:counts()};
  for(const {study:s,action} of rows){
   if(!s||s.blind||action!=='reply'||!s.order.length)continue;
   const g=s.ranker==='dialogue-v3'?groups.current:groups.legacy;
   g.n++;
   if(s.order.length===1)g.single++;
   if(s.selected==null)continue;
   g.explicit++;
   if(s.selected===-1)g.rejected++;
   else if(s.selected===s.recommended)g.first++;
   else g.other++;
  }
  return groups;
 }
 return {lookup,update,order,summary,scope,strategies,relations,intents,scenes,shortCode,choiceStats};
})();
if(typeof module!=='undefined')module.exports=Study;
