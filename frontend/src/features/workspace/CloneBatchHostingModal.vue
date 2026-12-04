<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CheckOutlined, ClockCircleOutlined, CloudUploadOutlined, DeleteOutlined, DownOutlined, EditOutlined, ExclamationCircleOutlined, PlusOutlined, UpOutlined } from '@ant-design/icons-vue'
import { message, Modal } from 'ant-design-vue'
import { createBatchJob, isInsufficientBeansError } from '../../api/client'
import { useAuthStore } from '../auth/auth-store'
import { cloneDefaults, maxCloneRequirementsLength } from './clone-model'
import { newCloneDraft, cloneReady, cloneParsing, cloneTaskParams, trackCloneSelection, type CloneDraft } from './clone-draft'
import type { BatchSelectionPayload } from './batch-model'
import CloneSourceEditor from './CloneSourceEditor.vue'
import CloneSettingsFields from './CloneSettingsFields.vue'
import BatchHistoryDrawer from './BatchHistoryDrawer.vue'
import BatchHostingShell from './BatchHostingShell.vue'
import { useDraftSession } from './draft-session'
const props=defineProps<{open:boolean; initialSettings:Record<string,unknown>}>()
const emit=defineEmits<{'update:open':[boolean];'require-auth':[];'open-pricing':[];selectHistory:[BatchSelectionPayload]}>()
const auth=useAuthStore(), tasks=ref<CloneDraft[]>([]), settings=ref<Record<string,unknown>>({...cloneDefaults()}), historyOpen=ref(false), submitting=ref(false), error=ref(''), busy=ref(new Set<string>())
const session=useDraftSession(()=>auth.user?.id)
let initialized=false
const available=computed(()=>tasks.value.filter(t=>cloneReady(t)&&t.confirmed&&validSettings(t)))
const count=computed(()=>available.value.reduce((n,t)=>n+t.selected.length,0))
const parsing=computed(()=>tasks.value.some(cloneParsing)||busy.value.size>0)
const price=computed(()=>auth.beanSummary?.beans_per_image)
function effective(task:CloneDraft) { const value={...settings.value,...task.overrides};return {...value,output_language:value.output_language==='自定义' ? String(value.custom_language??'').trim():value.output_language} }
function validSettings(task:CloneDraft) { const s=effective(task);const requirements=String(s.extra_requirements||'');return Boolean(s.output_language)&&requirements.length<=maxCloneRequirementsLength&&!(s.output_language==='无文字'&&/(?:保留|保持).{0,10}(?:文字|文案|原文)|(?:文字|文案|原文).{0,8}(?:不变|保留)/.test(requirements)) }
function globalChange(key:string,value:string) { settings.value={...settings.value,[key]:value};tasks.value=tasks.value.map(t=>Object.hasOwn(t.overrides,key)?t:{...t,confirmed:false}) }
function override(task:CloneDraft,key:string,value:string) { if(value===''||(key==='extra_requirements'&&!value.trim()))delete task.overrides[key];else task.overrides[key]=value;task.confirmed=false }
function add() { if(tasks.value.length>=100){message.warning('最多100个商品任务');return}tasks.value.push(newCloneDraft()) }
function setBusy(id:string,value:boolean) {if(!tasks.value.some(task=>task.id===id))return;const next=new Set(busy.value);if(value)next.add(id);else next.delete(id);busy.value=next}
function confirm(task:CloneDraft) { if(!cloneReady(task)||!validSettings(task)){message.warning('请先完成链接解析、选择参考图并检查语言及复刻要求');return}task.confirmed=true;void trackCloneSelection(task) }
function clearDraft(){session.invalidate();tasks.value=[newCloneDraft()];busy.value=new Set();error.value=''}
watch(()=>props.open,open=>{
 if(!open)return
 error.value=''
 if(!initialized){settings.value={...cloneDefaults(),...props.initialSettings};tasks.value=[newCloneDraft()];initialized=true}
}, {immediate:true})
watch(()=>auth.user?.id,()=>{
 session.invalidate();tasks.value=[];settings.value={...cloneDefaults()};busy.value=new Set()
 submitting.value=false;historyOpen.value=false;error.value='';initialized=false
 emit('update:open',false)
}, {flush:'sync'})
async function submit() {
 if(!auth.isAuthenticated){emit('require-auth');return}
 if(!auth.canUseBatchGeneration){emit('open-pricing');return}
 if(parsing.value||!available.value.length||submitting.value)return
 const chosen=[...available.value]
 const current=session.checkpoint()
 Modal.confirm({title:'确认提交爆款复刻任务',content:`提交 ${chosen.length} 个商品任务，生成 ${count.value} 张图片，跳过 ${tasks.value.length-chosen.length} 个未就绪或未确认任务。${price.value ? `预计消耗 ${count.value*price.value} 豆。` : '费用按当前图片计费规则计算。'}`,okText:'确认提交',cancelText:'返回检查',async onOk(){
  if(!current())return
  submitting.value=true;error.value=''
  try {
   await createBatchJob({business_type:'clone',global_params:settings.value,notification_config:{in_app:true,completion_toast:true},items:chosen.map(t=>({name:t.name||'商品任务',asset_ids:t.products.map(a=>a.id),overrides:effective(t),clone_params:cloneTaskParams(t)}))})
   if(!current())return
   tasks.value=tasks.value.filter(t=>!chosen.some(c=>c.id===t.id));if(!tasks.value.length)add();historyOpen.value=true;message.success('任务已进入批量托管队列')
  }catch(e){if(!current())return;if(isInsufficientBeansError(e))emit('open-pricing');error.value=e instanceof Error?e.message:'提交失败';throw e}finally{if(current())submitting.value=false}
 }})
}
</script>
<template>
  <BatchHostingShell
    :open="open"
    compact
    business-label="爆款复刻"
    description="一个任务对应一个商品，可使用多个参考链接，商品原图选填、最多3张同一商品的不同角度。"
    @update:open="emit('update:open', $event)"
  >
    <template #toolbar>
      <button type="button" class="ghost-action" :disabled="parsing || submitting" @click="clearDraft"><DeleteOutlined />清空</button>
      <button type="button" class="ghost-action" @click="historyOpen=true"><ClockCircleOutlined />生成记录</button>
    </template>
    <template #notice>
      <Transition name="batch-notice">
        <div v-if="error" class="batch-submit-notice" role="alert"><ExclamationCircleOutlined /><span>{{ error }}</span></div>
      </Transition>
    </template>

    <section class="batch-global-panel">
      <header><div><b>全局批量设置</b><span>应用于下方所有商品任务，单个商品可单独覆盖</span></div></header>
      <CloneSettingsFields :values="settings" @change="globalChange" />
    </section>

    <section class="batch-task-stack">
      <template v-for="(task,index) in tasks" :key="task.id">
        <article v-if="task.confirmed" class="batch-task-summary-card">
          <div class="batch-summary-media">
            <img v-if="task.products[0] || task.selected[0]" :src="task.products[0]?.url || `/api/v1/clone/reference-preview/${encodeURIComponent(task.selected[0]!)}`" :alt="task.name || `商品任务${index+1}`" />
            <CloudUploadOutlined v-else />
          </div>
          <b>{{ task.name || `商品任务${index+1}` }}</b>
          <nav>
            <button type="button" aria-label="编辑任务" :disabled="submitting" @click="task.confirmed=false"><EditOutlined /></button>
            <button type="button" aria-label="删除任务" :disabled="submitting" @click="tasks=tasks.filter(t=>t.id!==task.id)"><DeleteOutlined /></button>
          </nav>
        </article>
        <section v-show="!task.confirmed" class="batch-task-card clone-task-card">
          <header class="batch-task-header">
            <div>
              <input v-model="task.name" :placeholder="`商品任务${index+1}`" aria-label="商品任务名称" maxlength="200" @input="task.confirmed=false" />
              <span>{{ task.selected.length }} 张参考图 · 待确认</span>
            </div>
            <nav>
              <button type="button" class="ghost-action" :disabled="submitting || cloneParsing(task) || busy.has(task.id)" @click="tasks=tasks.filter(t=>t.id!==task.id)"><DeleteOutlined />删除</button>
              <button type="button" class="primary-action" :disabled="!cloneReady(task) || busy.has(task.id) || submitting" @click="confirm(task)"><CheckOutlined />确定</button>
            </nav>
          </header>
          <CloneSourceEditor
            v-model="tasks[index]!"
            entry="batch"
            @require-auth="emit('require-auth')"
            @busy="setBusy(task.id,$event)"
          />
          <section class="clone-task-overrides">
            <button type="button" class="batch-override-toggle" :aria-expanded="task.overridesOpen" @click="task.overridesOpen=!task.overridesOpen">单独调整参数<UpOutlined v-if="task.overridesOpen" /><DownOutlined v-else /></button>
            <CloneSettingsFields v-if="task.overridesOpen" :values="task.overrides" follow @change="(key,value)=>override(task,key,value)" />
          </section>
        </section>
      </template>
    </section>

    <button type="button" class="batch-add-task" :disabled="tasks.length>=100 || submitting" @click="add"><PlusOutlined /><span>新建商品任务</span><small>{{ tasks.length }} / 100</small></button>
    <footer class="batch-submit-bar">
      <div>
        <b>提交 {{ available.length }} 个商品任务 · {{ count }} 张图片</b>
        <span>跳过 {{ tasks.length-available.length }} 个任务{{ price ? ` · 预计消耗 ${count*price} 豆` : '' }}</span>
      </div>
      <button type="button" class="primary-action submit-batch-action" :disabled="!available.length || parsing || submitting" @click="submit">{{ submitting ? '提交中' : '提交任务' }}</button>
    </footer>
    <BatchHistoryDrawer v-model:open="historyOpen" business-type="clone" @select-tasks="emit('selectHistory',$event);emit('update:open',false)" />
  </BatchHostingShell>
</template>

<style scoped>
.clone-task-card .batch-task-header input { width: 100%; min-width: 0; padding: 0; border: 0; background: transparent; color: #151922; font-size: 16px; font-weight: 700; }
.clone-task-card .batch-task-header > div { min-width: 0; flex: 1; }
.clone-task-card .batch-task-header { display: flex; flex-wrap: wrap; align-items: center; }
.clone-task-card .batch-task-header nav { display: flex; }
.clone-task-card { padding: 12px; }
.clone-task-card .batch-task-body { margin-top: 10px; }
.clone-task-overrides { margin-top: 6px; }
.clone-task-overrides .batch-override-toggle { margin-top: 0; }
.batch-add-task small { color: #8b93a2; font-size: 12px; }
@media (max-height: 700px) {
  .clone-task-overrides .batch-override-toggle { height: 22px; }
}
</style>
