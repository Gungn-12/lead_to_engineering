'use strict';

(function () {
  const panel=$('reportAIPanel'), focus=$('reportAIFocus'), secret=$('reportAISecret');
  const generate=$('reportAIGenerate'), retry=$('reportAIRetry'), remove=$('reportAIRemove');
  const credential=$('reportAICredential'), status=$('reportAIStatus');
  const personal=$('reportAIPersonalSource'), site=$('reportAISiteSource');
  const provider=$('reportAIProvider'), access=$('reportAIAccess'), accessGroup=$('reportAIAccessGroup');
  const providerNames={openai:'OpenAI',deepseek:'DeepSeek',bailian:'阿里云百炼（北京）',kimi:'Kimi'};
  const evidenceAPI=globalThis.SmartReportAIData, section=globalThis.SmartReportAISection;
  const endpoint='/api/report-insight';
  const params=new URLSearchParams(location.search);
  let openDemoPanel=params.get('demo')==='training' && params.get('ai')==='personal';
  let boundSession=null, config=null, checking=false, active=null, evidence=null, saved=null;

  function message(text) {status.textContent=text;}
  function stateMessage() {
    if (!saved) return '';
    const label=section.focusNames[saved.focus];
    return focus.value===saved.focus ? '报告已包含「'+label+'」解读。' :
      '当前报告保留「'+label+'」。生成后将更新为「'+section.focusNames[focus.value]+'」。';
  }
  function buttons() {
    const missingCredential=personal.checked ? !secret.value.trim() :
      (!config?.available || (config.requiresAccess && !access.value.trim()));
    generate.disabled=!evidence || Boolean(active) || missingCredential;
    generate.textContent=active?'正在生成…':saved?'重新生成 AI 解读':'生成 AI 解读';
    remove.hidden=!saved;
    remove.disabled=Boolean(active);
    focus.disabled=Boolean(active);
    personal.disabled=Boolean(active);site.disabled=Boolean(active);
    provider.disabled=Boolean(active);secret.disabled=Boolean(active);access.disabled=Boolean(active);
  }
  function clearSecret() {secret.value='';access.value='';}

  function showEvidence(snapshot) {
    evidence=evidenceAPI.build(snapshot);
    if (!evidenceAPI.validateEvidence(evidence)) throw Error('本场可用指标不足');
    saved=section.read(snapshot,evidence);
    const items=evidence.facts.map(f=>{
      const item=document.createElement('li');
      item.textContent=evidenceAPI.describeFact(f);
      return item;
    });
    $('reportAIFacts').replaceChildren(...items);
    $('reportAIFactCount').textContent='查看将发送的 '+items.length+' 项指标';
  }
  function credentialFields() {
    $('reportAISiteOption').hidden=!config?.available;
    if (site.checked && !config?.available) {clearSecret();personal.checked=true;}
    $('reportAIProviderGroup').hidden=!personal.checked;
    credential.hidden=!personal.checked;
    accessGroup.hidden=personal.checked || !config?.requiresAccess;
    const name=providerNames[provider.value];
    $('reportAISecretLabel').textContent=name+' API Key';
    $('reportAIKimiHelp').hidden=provider.value!=='kimi';
    $('reportAISecretNote').textContent='密钥仅在内存中用于本次请求，经本站函数转发至 '+name+' 官方 API，费用计入你的 '+name+' 账户。'+(provider.value==='bailian'?'请使用北京地域的标准模型服务 API Key。':'');
    buttons();
  }
  function applyConfig() {
    credentialFields();
    retry.hidden=!config?.checkFailed;
    if (panel.open && !active)
      message(config?.checkFailed?'暂时无法检查项目模型。仍可尝试使用个人 API Key，或稍后重试。':stateMessage());
  }
  async function configure() {
    if (checking) return;
    checking=true;
    config=null;
    retry.hidden=true;credentialFields();message('正在检查项目模型是否可用…');
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),9000);
    try {
      const response=await fetch(endpoint,{method:'GET',cache:'no-store',redirect:'error',signal:controller.signal});
      if (!response.ok) throw Error();
      const settings=await response.json();
      if (typeof settings?.available!=='boolean' || typeof settings.requiresAccess!=='boolean') throw Error();
      config={available:settings.available,requiresAccess:settings.requiresAccess};
      applyConfig();
    } catch {
      config={available:false,requiresAccess:false,checkFailed:true};
      applyConfig();
    } finally {
      checking=false;
      clearTimeout(timer);
    }
  }
  function sync() {
    if (session!==boundSession) {
      if (active) active.abort();
      active=null;boundSession=session;evidence=null;saved=null;
      clearSecret();message('');
      personal.checked=true;provider.value='openai';credentialFields();
      panel.open=false;
      const last=session.protocol?.aiInsight?.focus;
      focus.value=section && Object.hasOwn(section.focusNames,last)?last:'overview';
    }
    panel.hidden=!section || !evidenceAPI || session.cursor===null || session.source==='bench' || Boolean(session.benchEvidence);
    if (panel.hidden) {panel.open=false;return;}
    if (openDemoPanel && session.source==='public' && !$('personal').classList.contains('hidden')) {
      openDemoPanel=false;
      personal.checked=true;credentialFields();panel.open=true;
      requestAnimationFrame(()=>{if(panel.open && !$('personal').classList.contains('hidden')) panel.scrollIntoView({block:'start'});});
    }
    if (panel.open) {
      try {showEvidence(session.snapshot());}
      catch {evidence=null;saved=null;message('本场缺少可供模型解读的指标。');buttons();return;}
      if (!config) {if (!checking) configure();}
      else if (!active) applyConfig();
    }
    buttons();
  }
  panel.addEventListener('toggle',()=>{
    if (panel.open) {sync();}
    else {clearSecret();buttons();}
  });
  [secret,access].forEach(input=>input.addEventListener('input',buttons));
  [personal,site,provider].forEach(control=>control.addEventListener('change',()=>{
    clearSecret();credentialFields();message(stateMessage());
  }));
  focus.addEventListener('change',()=>message(stateMessage()));
  retry.addEventListener('click',()=>{clearSecret();configure();});
  function updateReport(capture) {
    if (session===capture && !$('personal').classList.contains('hidden')) renderPersonalPreview();
  }
  async function archive(capture) {
    if (!['device','import'].includes(capture.source) || typeof persistSession!=='function') return '';
    try {
      const state=await persistSession('更新 AI 解读');
      return state.ok ? ' 已更新本场档案。' : ' 请下载完整 JSON 以保留修改。';
    } catch {
      return ' 请下载完整 JSON 以保留修改。';
    }
  }
  remove.addEventListener('click',async()=>{
    if (active || !saved) return;
    const capture=session;
    delete capture.protocol.aiInsight;
    saved=null;
    updateReport(capture);
    const suffix=await archive(capture);
    if(session===capture && !active) {message('已从本场报告移除 AI 解读。'+suffix);buttons();}
  });
  generate.addEventListener('click',async()=>{
    if (active || panel.hidden || session!==boundSession) return;
    if (recording) {message('请在结束本次采集后生成解读。');return;}
    const capture=session, selected=focus.value;
    let payload, signature;
    try {
      persistProtocol();
      const snapshot=capture.snapshot();
      // Recompute at click time. If the evidence changed while the form was open,
      // let the user review the actual payload before any network request.
      payload=evidenceAPI.build(snapshot);
      if (!evidenceAPI.validateEvidence(payload)) throw Error();
      signature=section.scope(snapshot,payload);
      if (!evidence || section.scope(snapshot,evidence)!==signature) {
        showEvidence(snapshot);message('本场指标已更新，请核对后再点击生成。');buttons();return;
      }
    } catch {message('当前指标不足，仍可查看本场基础报告。');return;}
    const headers={'Content-Type':'application/json','X-SmartMuscle-Focus':selected};
    const personalProvider=personal.checked ? provider.value : null;
    if (!window.isSecureContext) {message('请使用网站的 HTTPS 地址连接模型接口。');return;}
    if (personal.checked) {
      if (!Object.hasOwn(providerNames,personalProvider)) {message('请选择支持的服务商。');return;}
      if (!secret.value.trim()) {secret.focus();return;}
      headers.Authorization='Bearer '+secret.value.trim();
      headers['X-SmartMuscle-Provider']=personalProvider;
    } else {
      if (!config?.available) {message('项目模型暂不可用，可选择个人 API Key。');return;}
      if (config.requiresAccess) {
        if (!access.value.trim()) {access.focus();return;}
        headers['X-SmartMuscle-Access']=access.value.trim();
      }
    }
    const controller=new AbortController();
    active=controller;
    clearSecret();buttons();
    const providerLabel=personalProvider?providerNames[personalProvider]:'项目模型';
    message('正在通过'+providerLabel+'生成解读…');
    const timer=setTimeout(()=>controller.abort(),65000);
    try {
      const response=await fetch(endpoint,{method:'POST',headers,body:JSON.stringify(payload),cache:'no-store',redirect:'error',signal:controller.signal});
      const result=await response.json().catch(()=>null);
      if (!response.ok) {
        // The endpoint provides safe, localized errors. Never reflect an upstream body.
        const explanations={
          access_denied:'项目访问口令未通过验证。',key_rejected:(providerNames[personalProvider]||'模型服务商')+' 未接受本次密钥。',
          coding_plan_key:'本入口需使用百炼北京地域的标准模型服务 API Key。请在百炼控制台切换为该密钥。',
          quota:'模型接口当前限流或额度不足。',not_configured:'项目模型接口尚未配置。',
          evidence_invalid:'指标格式未通过服务端校验。',ungrounded:'模型输出未通过证据校验，请重新生成。',
          timeout:'模型响应超时，请稍后重试。',provider_error:'模型服务暂时不可用。'
        };
        throw Error(explanations[result?.code]||'接口未能完成本次解读，请稍后重试。');
      }
      if (session!==capture || active!==controller) return;
      const current=capture.snapshot(),currentEvidence=evidenceAPI.build(current);
      if (signature!==section.scope(current,currentEvidence)) throw Error('等待期间本场指标发生变化，请重新生成。');
      const record=section.create(current,currentEvidence,result?.narrative,selected);
      if (!record) throw Error('解读内容未通过证据校验，请重新生成。');
      capture.protocol.aiInsight=record;
      saved=section.read(current,currentEvidence);
      updateReport(capture);
      const suffix=await archive(capture);
      if (session===capture && active===controller) message('已将'+providerLabel+'生成的「'+section.focusNames[selected]+'」解读及逐段依据加入报告。'+suffix);
    } catch(error) {
      if (session===capture && active===controller) message((error?.name==='AbortError'?'请求已超时，请稍后重试。':
        error instanceof TypeError?'暂时无法连接模型接口。':error?.message||'生成失败。')+' 原有报告仍可使用。');
    } finally {
      clearTimeout(timer);
      if (active===controller) {active=null;buttons();}
    }
  });
  globalThis.SmartReportAIUI={sync};
  sync();
})();
