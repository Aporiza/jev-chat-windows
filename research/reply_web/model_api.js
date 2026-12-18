'use strict';
// Guest-only HTTP adapter. Endpoints and credentials are never serialized into study requests.
const ModelAPI=(()=>{
 const suffix={chat:'/chat/completions',responses:'/responses',anthropic:'/messages',gemini:'/models'};
 const standard={chat:'bearer',responses:'bearer',anthropic:'x-api-key',gemini:'x-goog-api-key'};
 const secret=/sk-[a-z0-9_-]{12,}|AIza[a-z0-9_-]{30,}|Bearer\s+\S{10,}/i;
 function target(p,customBase='',auth='auto',exact=false,origin=location.origin){
  if(!p||!Object.prototype.hasOwnProperty.call(suffix,p.protocol))throw Error('请先选择密钥所属的服务商。');
  const custom=p.id.startsWith('custom_');
  const input=(custom?customBase:p.base).trim();
  const invalid=Error('请填写可信的公共 HTTPS 地址，不含密钥、账号、查询参数或锚点。');
  if(!/^https:\/\//i.test(input)||input.length>1024||secret.test(input)||/[\s\\?#]/.test(input))throw invalid;
  let u;
  try{u=new URL(input)}catch{throw invalid}
  const h=u.hostname.replace(/\.$/,'');
  if(u.origin===origin||u.username||u.password||!h.includes('.')||
     /(^|\.)(localhost|local|internal|lan)$/.test(h)||
     /^(0|10|127|169\.254|172\.(1[6-9]|2\d|3[01])|192\.168)\.\d[\d.]*$/.test(h))throw invalid;
  exact=custom&&exact;
  let base=u.href.replace(/\/+$/,'');
  const tail=suffix[p.protocol];
  if(!exact&&base.endsWith(tail))base=base.slice(0,-tail.length);
  const header=custom&&auth!=='auto'?auth:standard[p.protocol];
  if(!['bearer','x-api-key','x-goog-api-key','api-key'].includes(header))throw invalid;
  return Object.freeze({provider:p.id,name:custom?u.host:p.name,protocol:p.protocol,
    host:u.host,base,header,exact});
 }
 function endpoint(t,model){
  if(t.exact)return t.base;
  if(t.protocol==='gemini')return t.base+'/models/'+encodeURIComponent(model.replace(/^models\//,''))+':generateContent';
  return t.base+suffix[t.protocol];
 }
 async function request(t,key,url,body,send){
  if(!key||url.includes(key))throw Error('请核对接入地址和密钥。');
  const headers=t.header==='bearer'?{Authorization:'Bearer '+key}:{[t.header]:key};
  if(t.protocol==='anthropic'){
   headers['anthropic-version']='2023-06-01';
   headers['anthropic-dangerous-direct-browser-access']='true';
  }
  if(body)headers['Content-Type']='application/json';
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),90000);
  try{
   const r=await send(url,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,
    credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer',signal:controller.signal});
   if(!r.ok){
    const hint={400:'请核对请求协议及模型 ID。',401:'请核对密钥和服务商是否匹配。',402:'请核对账户余额。',
     403:'请检查权限、网络地区或浏览器访问限制。',404:'请核对接口路径与模型 ID。',429:'请检查额度和请求频率。'};
    throw Error(t.name+' 请求失败（HTTP '+r.status+'）。'+(hint[r.status]||'请核对接口或稍后重试。'));
   }
   return await r.json();
  }catch(e){
   if(controller.signal.aborted)throw Error(t.name+' 请求超时，请稍后重试。');
   if(e instanceof TypeError)throw Error('浏览器无法直连 '+t.name+'。请检查网络、地址和服务商的跨域访问（CORS）限制。不会转发密钥。');
   if(e instanceof SyntaxError)throw Error(t.name+' 没有返回 JSON，请核对接口地址。');
   throw e;
  }finally{clearTimeout(timer)}
 }
 function validModel(id){
  return typeof id==='string'&&/^[\p{L}\p{N}_@][\p{L}\p{N}_@./:+-]{0,159}$/u.test(id)&&!id.includes('://')&&!secret.test(id)&&!/^sk-/i.test(id);
 }
 async function models(t,key,send=fetch){
  if(t.exact)throw Error('使用完整请求地址时，请手动填写模型 ID。');
  const result=await request(t,key,t.base+'/models',null,send);
  const list=t.protocol==='gemini'?result?.models:result?.data;
  if(!Array.isArray(list))throw Error(t.name+' 未提供兼容的模型列表，请手动填写。');
  const ids=list.filter(m=>!m?.supportedGenerationMethods||m.supportedGenerationMethods.includes('generateContent'))
   .map(m=>t.protocol==='gemini'?m?.name?.replace(/^models\//,''):m?.id)
   .filter(id=>validModel(id)&&!id.includes(key));
  return {models:[...new Set(ids)].sort().slice(0,2000)};
 }
 const texts=(parts,type)=>Array.isArray(parts)?parts.filter(p=>p&&!p.thought&&(!type||p.type===type)&&
  typeof p.text==='string').map(p=>p.text).join(''):'';
 function normalize(t,r){
  const u=r?.usage||{},g=r?.usageMetadata||{};
  let answer='',input_tokens=u.input_tokens,output_tokens=u.output_tokens,reason;
  if(t.protocol==='responses'){
   if(r?.status&&r.status!=='completed')throw Error(t.name+' 未完成生成，请检查模型限制。');
   answer=Array.isArray(r?.output)?r.output.filter(p=>p?.type==='message')
    .map(p=>texts(p.content,'output_text')).join(''):r?.output_text;
  }else if(t.protocol==='anthropic'){
   answer=texts(r?.content,'text');reason=r?.stop_reason;
  }else if(t.protocol==='gemini'){
   const c=r?.candidates?.[0];
   answer=texts(c?.content?.parts);reason=c?.finishReason;
   input_tokens=g.promptTokenCount;output_tokens=g.candidatesTokenCount;
  }else{
   const c=r?.choices?.[0],content=c?.message?.content;
   answer=typeof content==='string'?content:texts(content,'text');
   reason=c?.finish_reason;input_tokens=u.prompt_tokens;output_tokens=u.completion_tokens;
  }
  if(['length','max_tokens','MAX_TOKENS'].includes(reason))throw Error(t.name+' 回复被截断，请缩短输入或换用其他模型。');
  const count=x=>Number.isSafeInteger(x)&&x>=0&&x<1e12?x:null;
  return {answer,input_tokens:count(input_tokens),output_tokens:count(output_tokens)};
 }
 async function complete(t,key,model,body,send=fetch){
  if(!validModel(model)||model.includes(key))throw Error('请核对模型 ID。');
  const start=performance.now();
  const response=await request(t,key,endpoint(t,model),body,send);
  const result=normalize(t,response),a=result.answer;
  if(typeof a!=='string'||!a.trim()||a.length>12000||a.includes(key)||secret.test(a))
   throw Error(t.name+' 没有返回可用文本，请核对模型、协议或尝试基础代拟。');
  return {...result,latency_ms:Math.round(performance.now()-start)};
 }
 return {target,endpoint,models,validModel,complete,secret};
})();
if(typeof module!=='undefined')module.exports=ModelAPI;
