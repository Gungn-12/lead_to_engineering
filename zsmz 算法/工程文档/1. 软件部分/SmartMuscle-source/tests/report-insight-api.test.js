const {test}=require('node:test');
const assert=require('node:assert/strict');
const {Readable}=require('node:stream');
const api=require('../api/report-insight.js');

const payload={
  version:1,
  facts:Object.entries({source:'public',task:'dynamic',emg:'samples',imu:'missing',shape:'missing',rpe:'missing',posture:'missing'})
    .map(([id,value])=>({id,value}))
};
const narrative={paragraphs:[{text:'{{emg}}；{{shape}}。可对照原始曲线，核对本场可比较的信号。',refs:['emg','shape']}]};
const environment=['OPENAI_API_KEY','OPENAI_MODEL','OPENAI_BASE_URL','SMARTMUSCLE_AI_ACCESS_TOKEN'];
function settings(t,values={}) {
  for (const key of environment) {
    const saved=process.env[key];
    if (values[key]===undefined) delete process.env[key]; else process.env[key]=values[key];
    t.after(()=>{if (saved===undefined) delete process.env[key]; else process.env[key]=saved;});
  }
}
async function request(method='POST',body=payload,headers={},raw=false) {
  const req=Readable.from(raw?[Buffer.from(JSON.stringify(body))]:[]);
  req.method=method;
  req.headers={'content-type':'application/json',...headers};
  if (!raw) req.body=body;
  const result={headers:{},setHeader(k,v){this.headers[k]=v;},end(s){this.data=JSON.parse(s);}};
  await api(req,result);
  assert.equal(result.headers['Cache-Control'],'no-store');
  return result;
}
function completion(content=narrative,overrides={}) {
  return new Response(JSON.stringify({choices:[{finish_reason:'stop',message:{content:JSON.stringify(content)},...overrides}]}));
}
test('returns only configuration state and rejects unconfigured, disallowed, oversized and ungrounded requests before model invocation',async t=>{
  settings(t);
  const net=t.mock.method(globalThis,'fetch',()=>{throw Error('unexpected model call')});
  assert.deepEqual((await request('GET')).data,{available:false,requiresAccess:false});
  assert.equal((await request()).statusCode,503);
  assert.equal((await request('DELETE')).statusCode,405);
  const headers={authorization:'Bearer test-personal'};
  for(const [body,more,status] of [[{...payload,note:'private free text'},{},400],[{...payload,facts:[]},{},400],
    ['bad json',{},400],[payload,{'content-type':'text/plain'},415],[payload,{'content-length':'999999'},413],
    [payload,{'x-smartmuscle-focus':'anything'},400],
    [{version:1,facts:payload.facts.map(f=>({id:f.id,value:({source:'bench',task:'bench',rpe:'na',posture:'na'})[f.id]||f.value}))},{},400]]) {
    assert.equal((await request('POST',body,{...headers,...more})).statusCode,status);
  }
  assert.equal(net.mock.callCount(),0);
});
test('site credentials and optional site token stay on the selected provider path, and the prompt contains only curated facts and focus',async t=>{
  settings(t,{OPENAI_API_KEY:'test-site-key',OPENAI_BASE_URL:'https://example.test/v1/',OPENAI_MODEL:'project-model',SMARTMUSCLE_AI_ACCESS_TOKEN:'test-access'});
  const net=t.mock.method(globalThis,'fetch',async (url,options)=>{
    assert.equal(url,'https://example.test/v1/chat/completions');
    assert.equal(options.headers.Authorization,'Bearer test-site-key');
    assert.equal(options.redirect,'error');
    const query=JSON.parse(options.body);
    assert.equal(query.model,'project-model');
    assert.deepEqual(query.response_format,{type:'json_object'});
    assert.match(query.messages[0].content,/优先解读本人用力感/);
    assert.doesNotMatch(query.messages[0].content,/test-site-key|test-access/);
    assert.deepEqual(JSON.parse(query.messages[1].content).map(f=>f.id),payload.facts.map(f=>f.id));
    return completion();
  });
  assert.deepEqual((await request('GET')).data,{available:true,requiresAccess:true});
  assert.equal((await request()).data.code,'access_denied');
  assert.equal((await request('POST',payload,{'x-smartmuscle-access':'invalid'})).statusCode,403);
  const success=await request('POST',payload,{'x-smartmuscle-access':'test-access','x-smartmuscle-focus':'effort'},true);
  assert.equal(success.statusCode,200);
  assert.deepEqual(success.data,{narrative});
  assert.equal(net.mock.callCount(),1);
});
test('a personal key is sent only to the official endpoint using strict structured output, regardless of the project gateway',async t=>{
  settings(t,{OPENAI_API_KEY:'test-server',OPENAI_BASE_URL:'https://example.test/other',OPENAI_MODEL:'private-alias',SMARTMUSCLE_AI_ACCESS_TOKEN:'test-code'});
  t.mock.method(globalThis,'fetch',async (url,opt)=>{
    assert.equal(url,'https://api.openai.com/v1/chat/completions');
    assert.equal(opt.headers.Authorization,'Bearer test-personal');
    const body=JSON.parse(opt.body);
    assert.equal(body.store,false);
    assert.notEqual(body.model,'private-alias');
    assert.equal(body.response_format.json_schema.strict,true);
    assert.equal(body.response_format.json_schema.schema.additionalProperties,false);
    return completion();
  });
  const result=await request('POST',payload,{authorization:'Bearer test-personal'});
  assert.equal(result.statusCode,200);
  assert.deepEqual(result.data,{narrative});
});
test('upstream errors and unsupported claims produce safe errors without returning secrets, raw provider text or an unverified narrative',async t=>{
  settings(t);
  const queue=[
    [new Response('upstream-sensitive',{status:401}),401,'key_rejected'],
    [new Response('upstream-sensitive',{status:429}),429,'quota'],
    [new Response('upstream-sensitive',{status:500}),502,'provider_error'],
    [completion({paragraphs:[{text:'姿势准确率 99%',refs:['posture']}] }),422,'ungrounded'],
    [completion(narrative,{finish_reason:'length'}),422,'ungrounded'],
    [completion(null,{message:{refusal:'upstream-sensitive'}}),422,'ungrounded']
  ];
  let response;
  t.mock.method(globalThis,'fetch',async ()=>response);
  for(const [item,status,code] of queue) {
    response=item;
    const result=await request('POST',JSON.stringify(payload),{authorization:'Bearer test-personal'});
    assert.equal(result.statusCode,status);
    assert.equal(result.data.code,code);
    assert.doesNotMatch(JSON.stringify(result.data),/test-personal|upstream-sensitive|准确率 99%/);
  }
});

test('personal providers send credentials only to their chosen official endpoints with provider-specific JSON options',async t=>{
  settings(t,{OPENAI_API_KEY:'test-server',OPENAI_MODEL:'private-model',OPENAI_BASE_URL:'https://example.test/project'});
  let config;
  const choices=[
    {id:'deepseek',endpoint:'https://api.deepseek.com/chat/completions',model:'deepseek-flash',options:{max_tokens:1000,thinking:{type:'disabled'}}},
    {id:'bailian',endpoint:'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions',model:'qwen-plus',options:{max_tokens:1000,enable_thinking:false}},
    {id:'kimi',endpoint:'https://api.moonshot.cn/v1/chat/completions',model:'kimi-k3.1-pro',options:{reasoning_effort:'low',max_completion_tokens:2048}}
  ];
  const net=t.mock.method(globalThis,'fetch',async (url,opt)=>{
    assert.equal(url,config.endpoint);
    assert.equal(opt.redirect,'error');
    assert.equal(opt.headers.Authorization,'Bearer test-'+config.id);
    const {model,messages,response_format,...options}=JSON.parse(opt.body);
    assert.equal(model,config.model);
    assert.match(messages[0].content,/JSON/);
    assert.deepEqual(response_format,{type:'json_object'});
    assert.deepEqual(options,config.options);
    return completion();
  });
  for(const provider of choices) {
    config=provider;
    const reply=await request('POST',payload,{authorization:'Bearer test-'+provider.id,'x-smartmuscle-provider':provider.id});
    assert.equal(reply.statusCode,200);
    assert.deepEqual(reply.data,{narrative});
  }
  assert.equal(net.mock.callCount(),choices.length);
});
test('rejects unknown provider, ambiguous credentials and Aliyun coding-plan keys before making any network request',async t=>{
  settings(t,{OPENAI_API_KEY:'test-project',SMARTMUSCLE_AI_ACCESS_TOKEN:'test-code'});
  const net=t.mock.method(globalThis,'fetch',()=>{throw Error('unexpected provider call')});
  for(const [headers,code] of [
    [{'x-smartmuscle-provider':'https://example.test',authorization:'Bearer test-user'},'provider_invalid'],
    [{'x-smartmuscle-provider':'deepseek','x-smartmuscle-access':'test-code'},'credential_mode'],
    [{'x-smartmuscle-provider':'bailian',authorization:'Bearer test-user','x-smartmuscle-access':'test-code'},'credential_mode'],
    [{'x-smartmuscle-provider':'bailian',authorization:'Bearer sk-sp-test'},'coding_key']
  ]) {
    const reply=await request('POST',payload,headers);
    assert.equal(reply.statusCode,400);
    assert.equal(reply.data.code,code);
    assert.doesNotMatch(reply.data.error,/test-user|sk-sp-test|example.test/);
  }
  assert.equal(net.mock.callCount(),0);
});
