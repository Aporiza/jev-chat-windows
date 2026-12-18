'use strict';
const path=require('node:path'),assert=require('node:assert/strict'),fs=require('node:fs');
const source=path.resolve(process.argv[2]||'research/reply_web','study.js');
assert.ok(fs.existsSync(source),'Preference and blind study logic is missing');
const lab=require(source);
const choices=[{strategy:'direct',eligible:true,text:'收到'}, {strategy:'thanks',eligible:true,text:'谢谢啦！'}];
const trial={relation:'friend',intent:'accept',choices};
const sample={selected:1,usable:[],order:[0,1],blind:false};
let profiles=lab.update({},trial,sample,{warm:.25,brief:0,formal:-.25});
assert.equal(lab.lookup(profiles,trial).favored,'thanks');
assert.equal(lab.lookup(profiles,{...trial,relation:'teacher'}).prefs,null);
assert.equal(lab.lookup(profiles,{...trial,intent:'decline'}).prefs,null);
const support={...trial,intent:null,message:'唉，面试没过，今天好难过啊'};
const appointments={...trial,intent:null,message:'采访几点？'};
const scenes=lab.update({},support,sample,{warm:.4,brief:0,formal:0});
assert.equal(lab.lookup(scenes,appointments).prefs,null,'倾诉偏好不应串到时间确认');
assert.equal(lab.lookup(scenes,{...support,message:'比赛又失败了，很失落'}).prefs.warm,.4);
assert.ok(!JSON.stringify(scenes).includes('面试'));
assert.equal(lab.lookup(profiles,{...trial,intent:'accept'}).prefs.warm,.25);
assert.ok(!JSON.stringify(profiles).includes('谢谢'));
profiles=lab.update(profiles,trial,{...sample,selected:0},{warm:0,brief:0,formal:0});
assert.equal(lab.lookup(profiles,trial).favored,null);
const blind={blind:true,usable:[false,true],recommended:0,baseline:1,selected:1,order:[1,0],elapsed_ms:1500};
const stats=lab.summary([
 {task_action:'reply',study:blind},
 {task_action:'clarify',study:{...blind,recommended:1,baseline:null}},
 {task_action:'reply',study:{...blind,usable:[false,false],recommended:null,selected:-1}},
 {task_action:'wait',study:blind},
 {task_action:'reply',study:{...blind,blind:false}}, {version:'single-v1'}]);
for(const [k,v] of Object.entries({n:3,coverage:2,first:1,base:1,none:1}))assert.equal(stats[k],v,k);
assert.equal(lab.summary([]).n,0);
assert.deepEqual(lab.order({choices,order:[1]},false),[1]);
assert.deepEqual(lab.order({choices},true,()=>0),[1,0]);
console.log('Preference isolation, paired ranking metrics and blind order passed');

for(const s of ['xqz','BKT','tz？'])assert.ok(lab.shortCode(s));
for(const s of ['hi','OK','bye','test','哈喽','小林：xx','我：abc\n朋友：abc'])assert.ok(!lab.shortCode(s));
const explicit=(selected,n=2)=>({action:'reply',study:{blind:false,order:Array.from({length:n},(_,i)=>i),
 ranker:'dialogue-v3',selected,recommended:0}});
const grouped=lab.choiceStats([explicit(-1,1),explicit(null),explicit(1),explicit(0),
 {study:blind,action:'reply'}, {action:'wait',study:{blind:false}}, {action:'reply'},
 {action:'reply',study:{blind:false,order:[0],selected:null,recommended:0}}]);
assert.deepEqual(grouped.current,{n:4,single:1,explicit:3,rejected:1,first:1,other:1});
assert.deepEqual(grouped.legacy,{n:1,single:1,explicit:0,rejected:0,first:0,other:0});
assert.equal(lab.scope({...support,message:'最近有点烦'}),'friend/auto/care');
assert.equal(lab.scope({...support,message:'之前很烦；小王：晚安'}),'friend/auto/general');
console.log('Optional short-message cue and explicit-choice denominators passed');
