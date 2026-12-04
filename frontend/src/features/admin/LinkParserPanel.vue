<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../../api/client'
type Site={site:string;platform:string;label:string;enabled:boolean;adapter_version:string;concurrency:number;timeout_seconds:number;acceptance:string;versions:string[];scope:string;verification:Record<string,string>}
type Row={id:string;asin:string|null;product_id:string|null;site:string;platform:string;status:string;origin:string;adapter_version:string;image_count:number;error_code:string|null}
type Detail={calls?:{id:string;status:string;estimated_mills:number;confirmed_amount:number|null;provider:string;action?:string|null;currency:string;units_per_currency:number;remote_job_id?:string;remote_request_id?:string}[];id:string;site:string;source_url:string;resolved_url?:string;title:string;status:string;error:string|null;assets:{id:string;url:string;width:number;height:number}[];metadata:Record<string,unknown>;attempts:{number:number;status:string;image_count:number;duration_ms:number;error_code:string;stages:Record<string,unknown>[];result:Record<string,unknown>}[]}
type Metrics={costs?:{everyinfra_calls:number;everyinfra_gallery_rate:number|null;estimated_usd:number;confirmed_usd:number;calls:number;estimated_yuan:number;confirmed_yuan:number;unreconciled:number;web_success_rate:number|null;amazon_fallback_rate:number|null;api_returned_gallery:number;cost_per_usable_usd:number|null;confirmed_cost_per_complete_usd:number|null};counts:{accepted:number;closed:number;available:number;queued:number;running:number;complete:number;failed:number;first_available:number;first_closed:number;partial:number;cache_hits?:number};first_usable_rate:number|null;final_usable_rate:number|null;partial_rate:number|null;duration_ms:{p50:number|null;p95:number|null};queue_ms:{p50:number|null;p95:number|null};end_to_end_ms?:{p50:number|null;p95:number|null};browser_fallback_rate:number|null;cache_hit_rate?:number|null;download_failure_rate:number|null;failures:Record<string,number>;alerts:string[];quality:{status:string;sample_count:number;note:string;accuracy:number|null;recall:number|null;adapter_version?:string;created_at?:string};funnel:Record<string,number>;definitions:Record<string,string>;stages:Record<string,{p50:number|null;p95:number|null}>}
const props=withDefaults(defineProps<{mode?:'manage'|'ops'|'business'}>(),{mode:'manage'})
const providerKey=ref(''),providerLink=ref(''),configured=ref(false),connection=ref('')
type ModelCheck = {code?: string; model?: string; ready:boolean; reason?:string; max_reference_images?:number}
type CloneReadiness = {visual: ModelCheck; routes: Record<string,ModelCheck[]>; prompts: Record<string,string|null>; resolutions:Record<string,string>; workflow:string|null; runtime:{database:boolean;redis:boolean;worker_owner:boolean;workers_running:boolean}}
const readiness=ref<CloneReadiness|null>(null)
const policyPlatform=ref('taobao')
const policy=ref({concurrency:1,requests_per_minute:60,daily_budget_microdollars:0,pricing:{} as Record<string,number>,balance_microdollars:null as number|null,warning_microdollars:0,catalog:{} as Record<string,{action:string;microdollars:number}>})
const toDollars = (amount: number) => (amount / 1_000_000).toFixed(6)
const toMicros = (value: string | number) => Math.round(Number(value) * 1_000_000)
const budgetUsd = ref<string | number>('')
const warningUsd = ref<string | number>('')
const pricingUsd = ref<Record<string, string | number>>({})
async function loadAccount(){
 const {data}=await api.get('/admin/link-parsers/everyinfra')
 configured.value=data.configured
 policy.value=data
 budgetUsd.value=toDollars(policy.value.daily_budget_microdollars)
 warningUsd.value=toDollars(policy.value.warning_microdollars)
 pricingUsd.value=Object.fromEntries(Object.entries(policy.value.pricing).map(([platform, price])=>[platform,toDollars(price)]))
}
async function savePolicy(){
 busy.value=true
 try{
  const pricing=Object.fromEntries(Object.entries(pricingUsd.value).filter(([,value])=>Number(value)>0).map(([platform, price])=>[platform,toMicros(price)]))
  const next={...policy.value,pricing,daily_budget_microdollars:toMicros(budgetUsd.value),warning_microdollars:toMicros(warningUsd.value)}
  await api.put('/admin/link-parsers/everyinfra/policy',next)
  await loadAccount()
 }catch{error.value='保存失败，请核对报价和日预算'}finally{busy.value=false}
}
async function saveProvider(){
 busy.value=true;error.value='';connection.value=''
 try{
  await api.put('/admin/link-parsers/everyinfra',{key:providerKey.value})
  providerKey.value=''
  await loadAccount()
 }catch{error.value='EveryInfra 凭证保存失败'}finally{busy.value=false}
}
async function checkConnection(){
 busy.value=true;error.value='';connection.value=''
 try{
  const {data}=await api.post('/admin/link-parsers/everyinfra/test')
  connection.value='连接成功'+(data.requests_per_minute?'，账户每分钟上限 '+data.requests_per_minute+' 次':'')
  await loadAccount()
 }catch{error.value='EveryInfra 账户查询失败'}finally{busy.value=false}
}
async function testProvider(){
 busy.value=true;error.value=''
 try{
  const {data}=await api.post('/admin/link-parsers/everyinfra/diagnose',{link:providerLink.value})
  await open(data.id)
 }catch(e){error.value=e instanceof Error?e.message:'EveryInfra 测试失败'}finally{busy.value=false}
}
const sites=ref<Site[]>([]),rows=ref<Row[]>([]),metrics=ref<Metrics|null>(null),detail=ref<Detail|null>(null),link=ref(''),error=ref(''),busy=ref(false),page=ref(1),more=ref(false)
const site=ref('amazon_us'),platform=ref(''),version=ref(''),entry=ref(''),start=ref(''),end=ref(''),includeTests=ref(false),asin=ref(''),status=ref(''),errorCode=ref('')
let timer:ReturnType<typeof setTimeout>|undefined,closed=false
const percent=(v:number|null|undefined)=>v==null?'—':`${v.toFixed(1)}%`
const seconds=(v:number|null|undefined)=>v==null?'—':`${(v/1000).toFixed(2)}s`
function query(){return {site:site.value||undefined,platform:platform.value||undefined,version:version.value||undefined,entry:entry.value||undefined,include_tests:includeTests.value,start:start.value?new Date(start.value).toISOString():undefined,end:end.value?new Date(end.value).toISOString():undefined}}
async function refresh(){busy.value=true;error.value='';try{
 metrics.value=(await api.get('/admin/link-parsers/metrics',{params:query()})).data
 sites.value=(await api.get('/admin/link-parsers/sites')).data
 if(props.mode==='manage'){
  const [, configuration] = await Promise.all([loadAccount(), api.get<CloneReadiness>('/admin/link-parsers/clone-readiness')])
  readiness.value=configuration.data
  const result=(await api.get('/admin/link-parsers/records',{params:{page:page.value,site:site.value||undefined,platform:platform.value||undefined,version:version.value||undefined,product_id:asin.value||undefined,status:status.value||undefined,error_code:errorCode.value||undefined}})).data;rows.value=result.items;more.value=result.has_more
 }
}catch(e){error.value=e instanceof Error?e.message:'解析后台读取失败'}finally{busy.value=false}}
async function save(config:Site){busy.value=true;try{await api.put(`/admin/link-parsers/sites/${config.site}`,config);await refresh()}catch(e){error.value=String(e)}finally{busy.value=false}}
async function open(id:string){try{detail.value=(await api.get(`/admin/link-parsers/records/${id}`)).data;if(['queued','running'].includes(detail.value!.status)&&!closed)timer=setTimeout(()=>open(id),1500)}catch(e){error.value=String(e)}}
async function diagnose(){busy.value=true;try{const row=(await api.post('/admin/link-parsers/diagnose',{link:link.value})).data;await open(row.id);await refresh()}catch(e){error.value=e instanceof Error?e.message:'诊断失败'}finally{busy.value=false}}
async function reconcile(call:NonNullable<Detail['calls']>[number]){
 const amount=window.prompt('按供应商账单输入实际费用（'+call.currency+'）')
 if(amount===null||!/^[0-9]+([.][0-9]{1,6})?$/.test(amount))return
 try{await api.put('/admin/link-parsers/calls/'+call.id+'/cost',{amount_units:Math.round(Number(amount)*call.units_per_currency)});if(detail.value)await open(detail.value.id);await refresh()}catch{error.value='对账失败'}
}
async function retry(id:string){busy.value=true;try{await api.post(`/admin/link-parsers/records/${id}/retry`);await open(id);await refresh()}catch(e){error.value=String(e)}finally{busy.value=false}}
async function uploadReport(event:Event){const input=event.target as HTMLInputElement;const file=input.files?.[0];if(!file)return;busy.value=true;try{await api.post('/admin/link-parsers/quality',JSON.parse(await file.text()));await refresh()}catch(e){error.value=e instanceof Error?e.message:'报告格式不正确'}finally{busy.value=false;input.value=''}}
onMounted(refresh);onBeforeUnmount(()=>{closed=true;if(timer)clearTimeout(timer)})
</script>
<template><section class="parser-panel">
 <header><div><h2>{{mode==='manage'?'链接解析管理':mode==='ops'?'商品链接解析运维':'爆款复刻解析使用漏斗'}}</h2><p>按国家站独立管理：仅当前商品主图／副图，不包含详情页及A+。图库质量状态：{{metrics?.quality.status||'未验收'}}。</p></div><button class="admin-soft-button" :disabled="busy" @click="refresh">刷新</button></header>
 <div class="parser-filters"><label>平台<select v-model="platform" @change="site=''"><option value="">全部平台</option><option v-for="value in [...new Set(sites.map(option=>option.platform))]" :key="value" :value="value">{{value}}</option></select></label><label>站点<select v-model="site"><option value="">全部站点</option><option v-for="option in sites.filter(option=>!platform || option.platform===platform)" :key="option.site" :value="option.site">{{option.label}}</option></select></label><label>适配器版本<input v-model="version" placeholder="全部版本"/></label><label>入口<select v-model="entry"><option value="">全部</option><option value="single">首页</option><option value="batch">托管</option><option value="diagnostic">常规诊断</option><option value="everyinfra_test">指定接口诊断</option></select></label><label>开始<input v-model="start" type="datetime-local"/></label><label>结束<input v-model="end" type="datetime-local"/></label><label><input v-model="includeTests" type="checkbox"/>包含测试流量</label><button class="admin-soft-button" @click="page=1;refresh()">查询</button></div>
 <p v-if="error" class="parser-error" role="alert">{{error}}</p><p v-for="alert in metrics?.alerts" :key="alert" class="parser-alert">{{alert}}</p>
 <p v-if="metrics?.costs">EveryInfra 调用 {{metrics.costs.everyinfra_calls}} 次 · 预估 ${{metrics.costs.estimated_usd}} · 实扣 ${{metrics.costs.confirmed_usd}} · 历史万邦账单 ¥{{metrics.costs.confirmed_yuan}} · 待核 {{metrics.costs.unreconciled}} 笔</p><p v-if="metrics?.costs && mode==='ops'">Amazon 网页成功率 {{percent(metrics.costs.web_success_rate)}} · 付费兜底率 {{percent(metrics.costs.amazon_fallback_rate)}} · 接口图库率 {{percent(metrics.costs.everyinfra_gallery_rate)}} · 排队 {{metrics.counts.queued}} · 处理中 {{metrics.counts.running}} · 完整 {{metrics.counts.complete}} · 部分 {{metrics.counts.partial}} · 失败 {{metrics.counts.failed}}</p><p v-if="metrics?.costs && mode==='business'">每个完整套图的预估成本 ${{metrics.costs.cost_per_usable_usd ?? '—'}} · 已核实成本 ${{metrics.costs.confirmed_cost_per_complete_usd ?? '—'}}</p>
 <section v-if="mode==='manage'" class="parser-diagnostic">
  <h3>EveryInfra 电商接口</h3><p role="status">{{configured?'凭证已保存，可测试商品链接':'尚未配置凭证'}}</p>
  <form class="parser-filters" @submit.prevent="saveProvider">
   <label>API Key<input v-model="providerKey" type="password" autocomplete="new-password" maxlength="512" required/></label>
   <button class="admin-soft-button" :disabled="busy||!providerKey.trim()">保存凭证</button>
   <button type="button" class="admin-soft-button" :disabled="busy||!configured" @click="checkConnection">测试连接并同步余额</button>
  </form>
  <p v-if="connection" role="status">{{connection}}</p>
  <p v-if="configured">最近同步余额 {{policy.balance_microdollars===null?'—':'$'+(policy.balance_microdollars/1000000).toFixed(6)}}</p>
  <form v-if="configured" class="parser-filters" @submit.prevent="savePolicy">
   <label>账户并发<input v-model.number="policy.concurrency" type="number" min="1" max="3" required/></label>
   <label>每分钟提交上限<input v-model.number="policy.requests_per_minute" type="number" min="1" max="600" required/></label>
   <label>日预算（USD）<input v-model="budgetUsd" type="number" min="0" max="2000" step="0.000001" required/></label>
   <label>余额预警（USD）<input v-model="warningUsd" type="number" min="0" max="2000" step="0.000001" required/></label>
   <label>接口<select v-model="policyPlatform"><option v-for="(route,name) in policy.catalog" :key="name" :value="name">{{name}} / {{route.action}}</option></select></label>
   <label>每次报价（USD）<input v-model="pricingUsd[policyPlatform]" :placeholder="policy.catalog[policyPlatform] ? toDollars(policy.catalog[policyPlatform]!.microdollars) : ''" type="number" min="0.000001" max="2000" step="0.000001"/></label>
   <button class="admin-soft-button" :disabled="busy">保存预算和报价</button>
  </form>
  <label>测试商品直链<input v-model="providerLink" placeholder="粘贴已支持站点的商品直链"/></label>
  <p>保存凭证不发起调用。点击测试将请求一次商品详情，可能消耗EveryInfra 额度。返回图片供人工核对。</p>
  <button class="admin-soft-button" :disabled="busy||!configured||!providerLink.trim()" @click="testProvider">调用 EveryInfra 测试</button>
 </section>
 <section v-if="mode==='manage' && readiness" class="parser-diagnostic">
  <p>PostgreSQL 迁移 {{readiness.runtime.database ? '就绪' : '未就绪'}} · Redis {{readiness.runtime.redis ? '就绪' : '未就绪'}} · 后台任务 {{readiness.runtime.worker_owner ? (readiness.runtime.workers_running ? '运行中' : '未就绪') : 'HTTP 实例'}}</p>
  <h3>爆款复刻生成配置</h3>
  <p>参考图分析 · {{readiness.visual.model || '未配置'}} · {{readiness.visual.reason || (readiness.visual.ready ? '配置就绪' : '不可用')}}</p>
  <div v-for="(models, route) in readiness.routes" :key="route">
   <strong>{{route === 'clone_quality' ? '质量路线' : '速度路线'}}</strong>
   <p v-if="!models.length">尚未配置候选模型</p>
   <p v-for="model in models" :key="model.code">{{model.model}} · {{model.reason || '配置就绪'}} · 参考图上限 {{model.max_reference_images ?? '使用模型默认值'}}</p>
  </div>
  <p>生效工作流 {{readiness.workflow || '未启用'}}</p>
  <p v-for="(id, prompt) in readiness.prompts" :key="prompt">{{({ 'clone-style': '参考风格', 'clone-faithful': '高度复刻', 'content-safety-review': '安全审查' } as Record<string,string>)[prompt]}} · {{id || '未启用'}}<span v-if="readiness.resolutions[prompt]"> · {{readiness.resolutions[prompt]}}</span></p>
  <RouterLink to="/admin/providers">模型配置</RouterLink> · <RouterLink to="/admin/prompts">提示词管理</RouterLink>
 </section>
 <template v-if="metrics"><div v-if="mode!=='business'" class="parser-kpis"><article><small>首次可用率</small><b>{{percent(metrics.first_usable_rate)}}</b><span>{{metrics.counts.first_available}} / {{metrics.counts.first_closed}}</span></article><article><small>最终可用率</small><b>{{percent(metrics.final_usable_rate)}}</b><span>{{metrics.counts.available}} / {{metrics.counts.closed}}</span></article><article><small>部分解析率</small><b>{{percent(metrics.partial_rate)}}</b><span>{{metrics.counts.partial}} / {{metrics.counts.closed}}</span></article><article><small>总耗时P95／排队P95</small><b>{{seconds(metrics.end_to_end_ms?.p95??metrics.duration_ms.p95)}}</b><span>排队 {{seconds(metrics.queue_ms.p95)}}</span></article><article><small>实际处理P95（不含排队）</small><b>{{seconds(metrics.duration_ms.p95)}}</b></article><article><small>浏览器回退率</small><b>{{percent(metrics.browser_fallback_rate)}}</b></article><article><small>缓存命中率</small><b>{{percent(metrics.cache_hit_rate)}}</b><span>{{metrics.counts.cache_hits??0}} / {{metrics.counts.closed}}</span></article><article><small>下载失败率</small><b>{{percent(metrics.download_failure_rate)}}</b></article></div>
 <p class="parser-note">{{metrics.definitions.denominator}}。可用率只表示拿到有效商品图，不代表图库完整；缓存命中单列，真实联网稳定性测试须关闭缓存。</p>
 <div v-if="mode!=='ops'" class="parser-kpis"><article v-for="(value,key) in metrics.funnel" :key="key"><small>{{({requests:'发起解析',usable:'得到可用图',selected_links:'确认选图',submitted_links:'提交生成链接数',users:'使用人数',generated_users:'提交生成人数',selected_images:'提交图片数'} as Record<string,string>)[key]||key}}</small><b>{{value}}</b></article></div>
 <div v-if="mode!=='business'" class="parser-tables"><div><h3>失败原因</h3><p v-if="!Object.keys(metrics.failures).length">暂无失败记录</p><p v-for="(value,key) in metrics.failures" :key="key">{{key}}：{{value}}</p></div><div><h3>阶段耗时 P50 / P95</h3><p v-for="(value,key) in metrics.stages" :key="key">{{key}}：{{seconds(value.p50)}} / {{seconds(value.p95)}}</p></div><div><h3>标注集质量</h3><p>{{metrics.quality.status}} · {{metrics.quality.sample_count}} 个正式样本</p><p>{{metrics.quality.note}}</p><p>准确率 {{metrics.quality.accuracy==null?'—':percent(metrics.quality.accuracy*100)}} · 主图库召回率 {{metrics.quality.recall==null?'—':percent(metrics.quality.recall*100)}}</p><p>{{metrics.quality.adapter_version}} {{metrics.quality.created_at}}</p><label v-if="mode==='manage'">导入人工确认的验收报告JSON<input type="file" accept="application/json" :disabled="busy" @change="uploadReport"/></label></div></div></template>
 <template v-if="mode==='manage'"><div class="parser-sites"><article v-for="config in sites" :key="config.site"><h3>{{config.label}} <small>{{config.acceptance}}</small></h3><p>{{config.site.startsWith('amazon_')?'网页优先 · EveryInfra 兜底':'EveryInfra 商品详情接口'}}</p><p>{{config.scope}}</p><p v-for="(value,key) in config.verification" :key="key">{{({algorithm:'算法开发',regression:'离线回归',network:'真实联网',stability:'重复稳定性',quality:'人工图库质量',server:'目标服务器'} as Record<string,string>)[key]||key}}：{{value==='passed'?'通过':value==='failed'?'未通过':'待验证'}}</p><label><input v-model="config.enabled" type="checkbox" :disabled="!config.versions.length"/>开放解析</label><label>版本<select v-model="config.adapter_version" :disabled="!config.versions.length"><option v-for="v in config.versions" :key="v">{{v}}</option></select></label><label>并发<input v-model.number="config.concurrency" type="number" min="1" max="3" :disabled="!config.versions.length"/></label><label>超时秒<input v-model.number="config.timeout_seconds" type="number" min="15" max="120" :disabled="!config.versions.length"/></label><button class="admin-soft-button" :disabled="busy||!config.versions.length" @click="save(config)">保存配置／应用版本</button></article></div>
 <section class="parser-diagnostic"><h3>公开商品链接诊断</h3><input v-model="link" placeholder="粘贴公开商品链接（未开放站点也可诊断）" aria-label="诊断商品链接"/><button class="admin-soft-button" :disabled="busy||!link.trim()" @click="diagnose">开始诊断</button><p>单独标记为管理员测试；不调用生图模型。</p></section>
 <div class="parser-filters"><label>商品编号<input v-model="asin"/></label><label>状态<input v-model="status" placeholder="failed / partial_failed"/></label><label>错误类型<input v-model="errorCode" placeholder="STRUCTURE_UNRECOGNIZED"/></label><button class="admin-soft-button" @click="page=1;refresh()">筛选记录</button></div>
 <div class="parser-scroll"><table><thead><tr><th>站点／商品编号</th><th>状态</th><th>图片</th><th>版本</th><th>来源</th><th>错误</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.site}} / {{row.product_id||row.asin||'—'}}</td><td>{{row.status}}</td><td>{{row.image_count}}</td><td>{{row.adapter_version}}</td><td>{{row.origin}}</td><td>{{row.error_code||'—'}}</td><td><button @click="open(row.id)">详情</button><button :disabled="busy||['queued','running'].includes(row.status)" @click="retry(row.id)">重试</button></td></tr></tbody></table><p v-if="!rows.length">暂无解析记录</p></div><div class="parser-pages"><button :disabled="page<=1" @click="page--;refresh()">上一页</button><span>{{page}}</span><button :disabled="!more" @click="page++;refresh()">下一页</button></div></template>
 <a-modal :open="Boolean(detail)" title="解析诊断详情" width="900px" :footer="null" @cancel="detail=null;if(timer)clearTimeout(timer)"><template v-if="detail"><p>供应商调用 {{detail.calls?.length||0}} 次</p><p v-for="call in detail.calls" :key="call.id">{{call.provider}}<span v-if="call.action"> / {{call.action}}</span> · {{call.status}} · {{call.currency}} {{((call.confirmed_amount ?? call.estimated_mills)/call.units_per_currency).toFixed(6)}} <span v-if="call.remote_job_id"> · 任务 {{call.remote_job_id}}</span><span v-if="call.remote_request_id"> · 请求 {{call.remote_request_id}}</span> <button @click="reconcile(call)">核对账单</button></p><p>{{detail.title}} · {{detail.site}} · {{detail.status}}</p><p>原链接 <a :href="detail.source_url" target="_blank" rel="noopener noreferrer">{{detail.source_url}}</a></p><p v-if="detail.resolved_url">最终链接 <a :href="detail.resolved_url" target="_blank" rel="noopener noreferrer">{{detail.resolved_url}}</a></p><p>请求商品编号：{{detail.metadata.requested_product_id||detail.metadata.requested_asin||'—'}} · 当前商品编号：{{detail.metadata.product_id||detail.metadata.page_asin||'—'}}</p><p v-if="detail.metadata.identity_resolution && Object.keys(detail.metadata.identity_resolution as object).length">已按页面规范商品链接核实映射</p><p class="parser-error">{{detail.error}}</p><div class="parser-images"><figure v-for="asset in detail.assets" :key="asset.id"><img :src="asset.url" alt="解析图片"/><figcaption>{{asset.width}} × {{asset.height}}</figcaption></figure></div><details v-for="attempt in detail.attempts" :key="attempt.number"><summary>第{{attempt.number}}次 · {{attempt.status}} · {{attempt.image_count}}张 · {{seconds(attempt.duration_ms)}}</summary><pre>{{JSON.stringify(attempt,null,2)}}</pre></details></template></a-modal>
</section></template>
<style scoped>
.parser-panel{background:white;border:1px solid #e6e8ef;border-radius:14px;padding:22px;margin-top:20px}.parser-panel>header>button{flex-shrink:0;white-space:nowrap}.parser-panel>header{display:flex;justify-content:space-between;align-items:center;gap:20px}.parser-panel h2{font-size:20px;margin:0}.parser-panel p{font-size:13px;color:#7d8596;line-height:1.7}.parser-filters{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin:20px 0}.parser-panel label{display:grid;gap:6px;font-size:12px;color:#737b8b}.parser-panel input:not([type=checkbox]),.parser-panel select{border:1px solid #dddfea;border-radius:7px;padding:8px;min-width:0}.parser-filters input{max-width:170px}.parser-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin-top:18px}.parser-kpis article{background:#f7f7fc;border:1px solid #ececf4;border-radius:10px;padding:15px;display:grid;gap:10px}.parser-kpis small,.parser-kpis span{color:#8a91a1;font-size:12px}.parser-kpis b{font-size:24px}.parser-tables,.parser-sites{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:18px;margin:20px 0}.parser-sites article,.parser-tables>div{padding:18px;border:1px solid #e7e8f1;border-radius:10px}.parser-sites article label{margin-bottom:12px}.parser-sites small{font-weight:400;color:#999}.parser-diagnostic{padding:18px;background:#f7f7fc;border-radius:10px}.parser-diagnostic>input{width:min(80%,600px);margin-right:12px}.parser-error{color:#bd4058!important}.parser-alert{background:#fff4d7;color:#9a6900!important;padding:12px;border-radius:8px}.parser-scroll{overflow:auto}.parser-scroll table{width:100%;border-collapse:collapse;font-size:12px}.parser-scroll td,.parser-scroll th{padding:12px;text-align:left;border-bottom:1px solid #eee;white-space:nowrap}.parser-scroll button,.parser-pages button{color:#7661ff;padding:6px}.parser-pages{display:flex;justify-content:end;gap:12px;margin-top:14px}.parser-images{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.parser-images img{width:100%;height:130px;object-fit:contain}.parser-images figcaption{font-size:11px;color:#999}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f8f8fc;padding:12px;font-size:12px}@media(max-width:650px){.parser-panel{padding:14px}.parser-panel>header{align-items:start}.parser-images{grid-template-columns:repeat(2,1fr)}}
</style>
