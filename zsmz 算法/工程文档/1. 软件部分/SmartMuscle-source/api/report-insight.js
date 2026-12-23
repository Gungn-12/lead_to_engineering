'use strict';

const {timingSafeEqual} = require('node:crypto');
const {validateEvidence, describeFact, validateNarrative} = require('../assets/studio/report-ai-evidence.js');

const officialBase = 'https://api.openai.com/v1';
const defaultModel = 'gpt-4.1-mini';
const bodyLimit = 12 * 1024;
const responseLimit = 64 * 1024;
const compatibleOptions={max_tokens:1000};
const personalProviders=new Map([
  ['openai',{name:'OpenAI',base:officialBase,model:defaultModel}],
  ['deepseek',{name:'DeepSeek',base:'https://api.deepseek.com',model:'deepseek-flash',options:{...compatibleOptions,thinking:{type:'disabled'}}}],
  ['bailian',{name:'阿里云百炼（北京）',base:'https://dashscope.aliyuncs.com/compatible-mode/v1',model:'qwen-plus',options:{...compatibleOptions,enable_thinking:false}}],
  ['kimi',{
    name:'Kimi（月之暗面）',base:'https://api.moonshot.cn/v1',model:'kimi-k3.1-pro',
    options:{reasoning_effort:'low',max_completion_tokens:2048},timeoutMs:55000
  }]
]);

const guidance = [
  '你为智慧增肌训练报告写中文解读，读者是想了解本次表现的训练者。完整报告已由程序生成，你补充一到三段有针对性的话。',
  '输入是程序核过的事实清单。每条包含 id 和已经写好的中文事实。只使用清单；公开示例称「这次记录」，不要把示例称为用户本人。',
  '围绕一个具体观察组织每段，例如先回看哪段原始信号、哪个测量可用于核对用力感、还缺哪种证据。同一时段的变化只能描述关联。根据现有证据选择内容，不要泛泛罗列所有指标。',
  '引用时在 text 原样写 {{id}}，系统会将占位符替换成完整事实句。refs 必须恰好列出本段所有占位符的 id。建议每段使用一到三个不同占位符，避免重复。其他文字用于衔接、提出可核对的问题或回看建议。',
  '所有数值、趋势、是否收到信号、达标率和自评结果都由占位符承载。不要自行写任何数字、百分比、计量单位或增减方向，也不要自行改写指标或判断动作对错。没有录像或人工参考时保留姿态判断的限制。未标定通道不能代表毫米或整圈围度。',
  '不要推断生理疲劳、伤病、增肌成效、因果关系，也不提供诊断、重量处方或力竭建议。不要写 Markdown、HTML、标题或用户标识。',
  '仅输出 JSON 对象 {"paragraphs":[{"text":"…","refs":["…"]}]}。例如仅在 emg 和 shape 均出现在事实清单时，可写 {"paragraphs":[{"text":"{{emg}}；{{shape}}。可对照原始曲线，核对本场可比较的信号。","refs":["emg","shape"]}]}。'
].join('\n');

function respond(res, status, payload) {
  res.statusCode=status;
  res.setHeader('Cache-Control','no-store');
  res.setHeader('Content-Type','application/json; charset=utf-8');
  res.end(JSON.stringify(payload));
}

class RequestError extends Error {
  constructor(status,code,message) {
    super(message);
    this.status=status;
    this.code=code;
  }
}

async function readEvidence(req) {
  if (!/^application\/json\b/i.test(req.headers['content-type'] || '')) {
    throw new RequestError(415,'content_type','请求需要使用 JSON。');
  }
  const tooLarge=()=>new RequestError(413,'too_large','所选指标摘要过大。');
  if (Number(req.headers['content-length'])>bodyLimit) throw tooLarge();
  let input=req.body;
  if (input===undefined) {
    const chunks=[];
    let size=0;
    for await (const chunk of req) {
      const part=Buffer.isBuffer(chunk)?chunk:Buffer.from(chunk);
      size+=part.length;
      if (size>bodyLimit) throw tooLarge();
      chunks.push(part);
    }
    input=Buffer.concat(chunks).toString('utf8');
  }
  if (Buffer.isBuffer(input)) {
    if (input.length>bodyLimit) throw tooLarge();
    input=input.toString('utf8');
  }
  if (typeof input==='string') {
    if (Buffer.byteLength(input)>bodyLimit) throw tooLarge();
    try {input=JSON.parse(input);}
    catch {throw new RequestError(400,'invalid_json','指标摘要的 JSON 格式无效。');}
  } else if (Buffer.byteLength(JSON.stringify(input) || '')>bodyLimit) {
    throw tooLarge();
  }
  if (!validateEvidence(input)) throw new RequestError(400,'evidence_invalid','指标摘要未通过校验，请更新本场报告。');
  return input;
}

function siteConfig() {
  const key=process.env.OPENAI_API_KEY?.trim();
  if (!key) return null;
  let url;
  try {url=new URL(process.env.OPENAI_BASE_URL || officialBase);}
  catch {return null;}
  const loopback=['localhost','127.0.0.1','[::1]'].includes(url.hostname);
  if (url.username || url.password || url.search || url.hash ||
      !(url.protocol==='https:' || (url.protocol==='http:' && loopback))) return null;
  const base=url.href.replace(/\/+$/,'');
  return {base,key,model:process.env.OPENAI_MODEL?.trim()||defaultModel};
}

function modelConfig(req,site,access) {
  const header=req.headers.authorization;
  const selection=req.headers['x-smartmuscle-provider'];
  const provider=personalProviders.get(selection ?? 'openai');
  if (!provider) throw new RequestError(400,'provider_invalid','请选择已支持的个人 API 服务商。');
  if (header!==undefined) {
    if (req.headers['x-smartmuscle-access']!==undefined) throw new RequestError(400,'credential_mode','个人密钥和项目口令应分别使用。');
    if (typeof header!=='string' || !/^Bearer [^\s\x00-\x1F\x7F]{1,2048}$/i.test(header)) {
      throw new RequestError(401,'key_rejected','本次使用的 '+provider.name+' API 密钥格式无效。');
    }
    const key=header.slice(7);
    if (key.startsWith('sk-sp-')) throw new RequestError(400,'coding_key','这是阿里云编程套餐密钥。生成报告请使用阿里云百炼北京地域的通用 API Key。');
    return {...provider,key,personal:true};
  }
  if (selection!==undefined) throw new RequestError(400,'credential_mode','选择个人服务商后，请填写该服务商的 API 密钥。');
  if (!site) throw new RequestError(503,'not_configured','项目还没有配置可用的模型服务。');
  if (access) {
    const supplied=Buffer.from(String(req.headers['x-smartmuscle-access']||''));
    const expected=Buffer.from(access);
    if (supplied.length!==expected.length || !timingSafeEqual(supplied,expected)) {
      throw new RequestError(403,'access_denied','项目访问口令未通过验证。');
    }
  }
  return site;
}

const focusInstructions=new Map([
  ['overview','侧重本次训练整体观察，选择最值得回看的证据。'],
  ['technique','优先解读有依据的动作姿态、重复与节律。姿态证据不足时，指出可结合哪些采集或回看信息。'],
  ['effort','优先解读本人用力感与同段肌电或动作节律。结合已有证据提出一个便于回看的观察角度。']
]);

function responseFormat(facts) {
  const paragraph={type:'object',additionalProperties:false,required:['text','refs'],properties:{
    text:{type:'string'},
    refs:{type:'array',items:{type:'string',enum:facts.map(f=>f.id)}}
  }};
  return {type:'json_schema',json_schema:{
    name:'training_commentary',strict:true,
    schema:{type:'object',additionalProperties:false,required:['paragraphs'],properties:{
      paragraphs:{type:'array',items:paragraph}
    }}
  }};
}

async function completion(config,evidence,focus) {
  const official=new URL(config.base).origin==='https://api.openai.com';
  const endpoint=config.base.endsWith('/chat/completions')?config.base:config.base+'/chat/completions';
  const payload={
    model:config.model,
    messages:[
      {role:'system',content:guidance+'\n'+focusInstructions.get(focus)},
      {role:'user',content:JSON.stringify(evidence.facts.map(f=>({id:f.id,fact:describeFact(f)})))}
    ],
    response_format:official?responseFormat(evidence.facts):{type:'json_object'},
    ...(config.options ?? (official?{max_completion_tokens:1000,store:false}:compatibleOptions))
  };
  const signal=AbortSignal.timeout(config.timeoutMs ?? 23000);
  try {
    const upstream=await fetch(endpoint,{
      method:'POST',headers:{Authorization:'Bearer '+config.key,'Content-Type':'application/json'},
      redirect:'error',signal,body:JSON.stringify(payload)
    });
    if (!upstream.ok) {
      await upstream.body?.cancel();
      if (upstream.status===429) throw new RequestError(429,'quota','模型服务请求过多或额度不足，请稍后重试。');
      if (config.personal && [401,403].includes(upstream.status)) throw new RequestError(401,'key_rejected',config.name+' 拒绝了本次 API 密钥或模型访问权限。');
      if (upstream.status===402) throw new RequestError(429,'quota',(config.name||'模型服务')+' 的账户额度不足。');
      throw new RequestError(502,'provider_error','模型服务暂不可用，请检查模型配置或稍后重试。');
    }
    const chunks=[];
    let bytes=0;
    for await (const chunk of upstream.body) {
      bytes+=chunk.length;
      if (bytes>responseLimit) throw new RequestError(502,'provider_error','模型响应超过长度限制。');
      chunks.push(chunk);
    }
    let narrative;
    try {
      const result=JSON.parse(Buffer.concat(chunks).toString('utf8'));
      const choice=result.choices?.[0];
      if (choice?.finish_reason==='stop' && !choice.message?.refusal && typeof choice.message?.content==='string') {
        narrative=JSON.parse(choice.message.content);
      }
    } catch { /* Validate the draft below and return a user-facing error. */ }
    if (!narrative || !validateNarrative(narrative,evidence)) {
      throw new RequestError(422,'ungrounded','AI 解读未通过本场证据核对。完整报告仍可查看，可以重新生成解读。');
    }
    return narrative;
  } catch (error) {
    if (error instanceof RequestError) throw error;
    if (signal.aborted) throw new RequestError(504,'timeout','模型响应超时，请稍后重试。');
    throw new RequestError(502,'provider_error','无法取得模型响应，请稍后重试。');
  }
}

module.exports=async function reportInsight(req,res) {
  try {
    const site=siteConfig(), access=process.env.SMARTMUSCLE_AI_ACCESS_TOKEN?.trim();
    if (req.method==='GET') return respond(res,200,{available:Boolean(site),requiresAccess:Boolean(site && access)});
    if (req.method!=='POST') {
      res.setHeader('Allow','GET, POST');
      throw new RequestError(405,'method','此接口支持 GET 和 POST。');
    }
    const config=modelConfig(req,site,access);
    const focus=req.headers['x-smartmuscle-focus'] ?? 'overview';
    if (!focusInstructions.has(focus)) throw new RequestError(400,'focus_invalid','不支持该解读侧重点。');
    const evidence=await readEvidence(req);
    if (evidence.facts.some(f=>f.id==='source' && f.value==='bench')) throw new RequestError(400,'evidence_invalid','台架记录不适用人体训练解读。');
    const narrative=await completion(config,evidence,focus);
    return respond(res,200,{narrative});
  } catch (error) {
    if (error instanceof RequestError) return respond(res,error.status,{code:error.code,error:error.message});
    return respond(res,500,{code:'internal_error',error:'AI 解读暂时无法生成，完整报告仍可查看。'});
  }
};
