<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { ClockCircleOutlined, MenuFoldOutlined } from '@ant-design/icons-vue'
import { api, retryItem, isInsufficientBeansError, type Job, type JobItem, type Version } from '../../api/client'
import { useAuthStore } from '../auth/auth-store'
import ModelPreferencePicker from './ModelPreferencePicker.vue'
import WorkspaceBatchEntry from './WorkspaceBatchEntry.vue'
import WorkspaceGenerateButton from './WorkspaceGenerateButton.vue'
import CloneSourceEditor from './CloneSourceEditor.vue'
import historyPlaceholder from '../../assets/clone-showcase/speaker-source-360.webp'
import CloneWelcomeShowcase from './CloneWelcomeShowcase.vue'
import CloneBatchHostingModal from './CloneBatchHostingModal.vue'
import CloneResultWorkspace from './CloneResultWorkspace.vue'
import { cloneResultReferenceId } from './clone-result-reference'
import { cloneDefaults, cloneLanguages, cloneRatios, maxCloneRequirementsLength } from './clone-model'
import { newCloneDraft, cloneReady, cloneParsing, cloneTaskParams, trackCloneSelection, type CloneDraft } from './clone-draft'
import type { BatchSelectionPayload } from './batch-model'
import { useDraftSession } from './draft-session'
import { latestActiveWorkspaceJob } from './workspace-model'
const props = withDefaults(defineProps<{ includeWatermark?: boolean }>(), { includeWatermark: true })
const emit = defineEmits<{
  'require-auth': []
  'open-pricing': []
  'result-action': [action: 'preview' | 'edit' | 'text-edit' | 'script', item: JobItem]
  'update:includeWatermark': [value: boolean]
}>()
const auth=useAuthStore(), form=ref(cloneDefaults()), draft=ref<CloneDraft>(newCloneDraft()), job=ref<Job|null>(null), history=ref<Job[]>([])
const historyOpen=ref(false), mobileOpen=ref(false), submitting=ref(false), sourceBusy=ref(false), batchOpen=ref(false), resultBusy=ref(false), error=ref('')
const batchSelection=ref<BatchSelectionPayload|null>(null)
const resultJobs=computed(()=>batchSelection.value ? batchSelection.value.tasks.map(t=>t.item.generation_job).filter((j):j is Job=>Boolean(j)) : job.value?[job.value]:[])
const batchNames=computed(()=>Object.fromEntries((batchSelection.value?.tasks ?? []).flatMap(({batchCreatedAt,item})=>item.generation_job ? [[item.generation_job.id, `${new Date(batchCreatedAt).toLocaleString()} · ${item.name || `商品任务${item.index}`}`]] : [])))
const parseActive=computed(()=>cloneParsing(draft.value)), active=computed(()=>['queued','running','cancelling'].includes(job.value?.status??''))
const selectedLanguage=computed(()=>form.value.output_language==='自定义'?form.value.custom_language.trim():form.value.output_language)
let timer:ReturnType<typeof setTimeout>|undefined, stopped=false
const session = useDraftSession(() => auth.user?.id)
const failedHistoryImages = ref(new Set<string>())
function historyThumbnail(entry: Job) {
 if(failedHistoryImages.value.has(entry.id))return historyPlaceholder
 for(const item of entry.items){
  const version=item.versions.find(version=>version.id===item.current_version_id) ?? item.versions.at(-1)
  if(version?.url)return version.url
 }
 const references=entry.params.reference_assets as {url?:string}[] | undefined
 return references?.[0]?.url || historyPlaceholder
}
async function openHistoryJob(entry: Job) {
 const current = beginResultSelection()
 try {
  const {data}=await api.get<Job>(`/clone/jobs/${entry.id}`)
  if(!current())return
  batchSelection.value=null;job.value=data;historyOpen.value=false;pollSoon()
 }catch(e){if(current())handleError(e)}
}
function beginResultSelection() {
 session.invalidate()
 if(timer)clearTimeout(timer)
 submitting.value=false;resultBusy.value=false
 return session.checkpoint()
}
function signedIn(){if(auth.isAuthenticated)return true;emit('require-auth');return false}
function handleError(e:unknown){if(isInsufficientBeansError(e))emit('open-pricing');else error.value=e instanceof Error?e.message:'操作失败，请重试'}
function pollSoon(){if(timer)clearTimeout(timer);if(!stopped&&(active.value||batchSelection.value?.tasks.some(t=>['queued','running'].includes(t.item.status))))timer=setTimeout(poll,1800)}
async function poll(){
 const current=session.checkpoint(), selection=batchSelection.value, activeJob=job.value
 try {
  if(selection){
   const ids=[...new Set(selection.tasks.map(t=>t.batchId))]
   const rows=await Promise.all(ids.map(async id=>(await api.get(`/batch-jobs/${id}`)).data))
   if(!current())return
   batchSelection.value={...selection,tasks:selection.tasks.map(t=>({...t,item:rows.find(b=>b.id===t.batchId)?.items.find((i:{id:string})=>i.id===t.item.id)??t.item}))}
  } else if(activeJob&&active.value){
   const {data}=await api.get<Job>(`/clone/jobs/${activeJob.id}`)
   if(!current())return
   job.value=data
  }
 }catch(e){if(current())handleError(e)}
 if(current())pollSoon()
}

async function generate(){
 if(!signedIn()||!cloneReady(draft.value)||!selectedLanguage.value)return
 if (form.value.extra_requirements.length > maxCloneRequirementsLength) {
  error.value = `统一复刻要求最多 ${maxCloneRequirementsLength} 字，请缩短后提交`
  return
 }
 const current=beginResultSelection()
 submitting.value=true;error.value=''
 try{
  void trackCloneSelection(draft.value)
  const {custom_language,...settings}=form.value
  const {data}=await api.post<Job>('/clone/jobs',{...settings,output_language:selectedLanguage.value,...cloneTaskParams(draft.value)})
  if(!current())return
  job.value=data;batchSelection.value=null;mobileOpen.value=false;pollSoon()
 }catch(e){if(current())handleError(e)}finally{if(current())submitting.value=false}
}
async function updateCurrentJob(action:'cancel'|'retry-failed') {
 if(!job.value||resultBusy.value)return
 const current=session.checkpoint(), id=job.value.id
 resultBusy.value=true
 try{const {data}=await api.post<Job>(`/clone/jobs/${id}/${action}`);if(current()){job.value=data;pollSoon()}}
 catch(e){if(current())handleError(e)}finally{if(current())resultBusy.value=false}
}
function cancel(){return updateCurrentJob('cancel')}
function retry(){return updateCurrentJob('retry-failed')}

function replaceResultJob(updated: Job) {
  if (job.value?.id === updated.id) job.value = updated
  if (batchSelection.value) {
    batchSelection.value = { ...batchSelection.value, tasks: batchSelection.value.tasks.map(task =>
      task.item.generation_job?.id === updated.id
        ? { ...task, item: { ...task.item, generation_job: updated } }
        : task) }
  }
}

function applyResultVersion(id: string, version: Version): JobItem | null {
  const owner = resultJobs.value.find(result => result.items.some(item => item.id === id))
  const original = owner?.items.find(item => item.id === id)
  if (!owner || !original) return null
  const updated = { ...original, current_version_id: version.id, versions: [...original.versions.filter(v => v.id !== version.id), version] }
  replaceResultJob({ ...owner, items: owner.items.map(item => item.id === id ? updated : item) })
  return updated
}

async function retryOne(item: JobItem) {
  if (item.status !== 'failed' || resultBusy.value || !signedIn()) return
  const current = session.checkpoint()
  resultBusy.value = true
  try {
    const updated = await retryItem(item.id)
    if(!current())return
    replaceResultJob(updated)
    if (updated.items.find(row => row.id === item.id)?.status === 'succeeded') message.success('单图已重新生成')
    pollSoon()
  } catch (e) { if(current())handleError(e) }
  finally { if(current())resultBusy.value = false }
}
async function openHistory(){if(!signedIn())return;const current=session.checkpoint();try{const {data}=await api.get<Job[]>('/clone/jobs');if(current()){history.value=data;historyOpen.value=true}}catch(e){if(current())handleError(e)}}
function openBatch(){if(!signedIn())return;if(!auth.canUseBatchGeneration){emit('open-pricing');return}batchOpen.value=true}
function openHistoryResult(entry: Job) {
 beginResultSelection();batchSelection.value=null;job.value=entry;historyOpen.value=false;pollSoon()
}
function openBatchSelection(selection:BatchSelectionPayload){beginResultSelection();batchSelection.value=selection;mobileOpen.value=false;pollSoon()}
function startNewTask(){
 beginResultSelection()
 draft.value=newCloneDraft();form.value=cloneDefaults();job.value=null;batchSelection.value=null
 error.value='';sourceBusy.value=false;historyOpen.value=false;mobileOpen.value=false
}
async function restoreActiveJob(){
 if(!auth.user?.id)return
 const current=session.checkpoint()
 try{
  const {data}=await api.get<Job[]>('/clone/jobs')
  if(!current())return
  job.value=latestActiveWorkspaceJob(data)
  pollSoon()
 }catch{/* History remains available for a manual retry. */}
}
watch(()=>auth.user?.id,()=>{
 startNewTask();batchOpen.value=false;history.value=[];failedHistoryImages.value=new Set()
 void restoreActiveJob()
}, {flush:'sync'})
onMounted(restoreActiveJob)
onBeforeUnmount(()=>{stopped=true;if(timer)clearTimeout(timer)})
function referenceForItem(id: string): string | null {
  const owner = resultJobs.value.find(result => result.items.some(item => item.id === id))
  const item = owner?.items.find(item => item.id === id)
  return owner && item ? cloneResultReferenceId(owner,item) : null
}
defineExpose({startNewTask,openHistory,applyResultVersion,referenceForItem})
const statusText:Record<string,string>={queued:'等待中',running:'生成中',cancelling:'取消中',succeeded:'已完成',partial_failed:'部分失败',failed:'失败',cancelled:'已取消',partial_cancelled:'部分取消'}
</script>

<template>
  <div class="clone-workspace">
    <button class="clone-mobile-button" @click="mobileOpen=true"><MenuFoldOutlined />参数</button>
    <div v-if="mobileOpen" class="clone-scrim" @click="mobileOpen=false" />
    <aside class="clone-config" :class="{ open: mobileOpen }" aria-label="爆款复刻参数">
      <WorkspaceBatchEntry :locked="!auth.canUseBatchGeneration" @open="openBatch" @close="mobileOpen=false" />
      <div class="clone-fields">
        <CloneSourceEditor :key="draft.id" v-model="draft" @require-auth="emit('require-auth')" @busy="sourceBusy=$event" />
        <section class="form-section clone-generation-settings">
          <div class="section-title"><span>3</span><strong>生成设置</strong></div>
          <fieldset class="clone-mode-field"><legend>复刻程度</legend><div class="clone-modes">
            <label :class="{chosen:form.clone_mode==='style'}"><input v-model="form.clone_mode" type="radio" value="style" /><span><b>参考风格</b><small>参考风格与结构，重新设计场景</small></span></label>
            <label :class="{chosen:form.clone_mode==='faithful'}"><input v-model="form.clone_mode" type="radio" value="faithful" /><span><b>高度复刻</b><small>保持画面结构，替换商品与文案</small></span></label>
          </div></fieldset>
          <div class="field-grid clone-field-grid">
            <label>图片语言<select v-model="form.output_language" aria-label="图片语言"><option v-for="language in cloneLanguages" :key="language">{{ language }}</option></select></label>
            <label>画面比例<select v-model="form.aspect_ratio" aria-label="图片比例"><option v-for="ratio in cloneRatios" :key="ratio" :value="ratio">{{ ratio==='reference' ? '参考图比例' : ratio }}</option></select></label>
            <label v-if="form.output_language==='自定义'" class="clone-wide">自定义语言<input v-model="form.custom_language" aria-label="自定义语言" placeholder="请输入目标语言" maxlength="80" /></label>
          </div>
        </section>
        <section class="form-section clone-copy-section">
          <div class="section-title"><span>4</span><strong>统一复刻要求（选填）</strong></div>
          <textarea v-model="form.extra_requirements" class="clone-copy-field" aria-label="统一复刻要求（选填）" rows="3" :maxlength="maxCloneRequirementsLength" placeholder="例如：保持参考图文字不变，只替换商品。也可填写商品卖点。" />
          <ModelPreferencePicker v-model="form.model_preference" />
        </section>
        <p v-if="error" class="clone-error" role="alert">{{ error }}</p>
      </div>
      <footer class="clone-footer"><p class="clone-help">预计生成 {{ draft.selected.length }} 张{{auth.beanSummary ? ` · 消耗 ${draft.selected.length*auth.beanSummary.beans_per_image} 豆` : ''}}</p><WorkspaceGenerateButton :count="draft.selected.length" :busy="submitting" :disabled="!draft.selected.length || !selectedLanguage || resultBusy || active || parseActive || sourceBusy" @generate="generate" /></footer>
    </aside>
    <main class="clone-canvas" :class="{ 'clone-canvas--welcome': !resultJobs.length }">
      <CloneWelcomeShowcase v-if="!resultJobs.length" />
      <CloneResultWorkspace v-else :jobs="resultJobs" :batch-item-ids="batchSelection?.tasks.map(task => task.item.id)"
        :batch-names="batchNames" :include-watermark="props.includeWatermark" :busy="resultBusy || submitting"
        @action="(action, item) => emit('result-action', action, item)" @retry="retryOne" @retry-all="retry" @cancel="cancel"
        @update:include-watermark="emit('update:includeWatermark', $event)" @upgrade="emit('open-pricing')" />
    </main>
    <a-drawer v-model:open="historyOpen" title="爆款复刻历史" width="420">
      <div class="history-list">
        <button v-for="entry in history" :key="entry.id" @click="openHistoryJob(entry)">
          <img :src="historyThumbnail(entry)" alt="历史缩略图" @error="failedHistoryImages.add(entry.id)" />
          <span>
            <b>爆款复刻 · {{ entry.count }} 张</b>
            <small><ClockCircleOutlined />{{ new Date(entry.created_at).toLocaleString() }}</small>
            <em>{{ entry.status }} · {{ entry.dry_run ? 'Dryrun' : 'Live' }}</em>
          </span>
        </button>
        <p v-if="!history.length">暂无历史任务</p>
      </div>
    </a-drawer>
    <CloneBatchHostingModal v-model:open="batchOpen" :initial-settings="form" @require-auth="emit('require-auth')" @open-pricing="emit('open-pricing')" @select-history="openBatchSelection" />
  </div>
</template>

<style scoped>
.clone-workspace{position:absolute;inset:54px 0 0 72px;display:flex;min-width:0;min-height:0;flex:1;background:var(--canvas,#f2f3f5);color:var(--text,#1f2329)}
.clone-config{width:398px;flex-shrink:0;background:#fff;display:flex;flex-direction:column;border-right:1px solid var(--line,#e8e9ef);min-height:0}.clone-fields{overflow-y:auto;overflow-x:hidden;flex:1;min-height:0;scrollbar-width:thin}.clone-fields>.form-section{margin:0}
.clone-mode-field{border:0;padding:0;margin:0 0 15px;min-width:0}.clone-mode-field legend{font-size:11px;color:#6b7280;margin-bottom:7px}.clone-modes { display: flex; padding: 3px; border: 1px solid #dedee4; border-radius: 7px; }
.clone-modes label { flex: 1; position: relative; padding: 8px; border-radius: 4px; cursor: pointer; text-align: center; font-size: 12px; }
.clone-modes label.chosen { background: #eee9ff; color: #5938cc; }
.clone-modes label:has(input:focus-visible) { outline: 2px solid var(--purple); outline-offset: -2px; }
.clone-modes input, .clone-modes small { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
.clone-copy-field { background: #f7f7f9; border-color: #e6e6eb; }
.clone-field-grid input{border:1px solid #e1e3e8;border-radius:8px;background:#fff;padding:9px 10px;color:#2c3037;outline:none;min-width:0;width:100%;box-sizing:border-box}.clone-field-grid input:focus{border-color:var(--purple,#6c5ce7)}.clone-wide{grid-column:1/-1}.clone-copy-field{display:block;width:100%;min-height:84px;margin-bottom:12px;font-size:12px}.clone-copy-section :deep(.model-preference-row){margin-top:14px}
.clone-footer{flex-shrink:0;padding:13px 22px 16px;border-top:1px solid var(--line,#e8e9ef);background:#fff}.clone-help{font-size:11px;line-height:1.6;color:#9299a5;margin:0 0 9px}.clone-fields>.clone-error{padding:0 22px}.clone-workspace button:disabled{cursor:not-allowed}
.clone-copy-section :deep(.model-preference-menu) { top: auto; bottom: calc(100% + 6px); }
.clone-canvas{flex:1;min-width:0;overflow:auto}.clone-canvas--welcome{container:clone-canvas / inline-size}.clone-error{color:#bc394b;font-size:13px;line-height:1.6}.clone-mobile-button{display:none}

@media(max-width:900px){.clone-config{width:348px}}
@media(max-width:760px){.clone-workspace{inset:54px 0 64px 0}.clone-config{position:fixed;top:54px;bottom:64px;left:0;z-index:42;width:min(92vw,398px);transform:translateX(-105%);transition:transform .25s}.clone-config.open{transform:none}.clone-mobile-button{display:flex;align-items:center;gap:6px;position:fixed;right:14px;top:66px;z-index:35;border:1px solid var(--line,#e8e9ef);border-radius:9px;background:#fff;color:#4e5969;padding:8px 11px;font-size:12px;box-shadow:0 4px 14px #0000001a}.clone-scrim{position:fixed;inset:54px 0 64px;background:#0005;z-index:41}}
</style>
