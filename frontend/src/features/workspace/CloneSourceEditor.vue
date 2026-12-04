<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { CloudUploadOutlined, LinkOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import { confirmCloneImport } from './clone-import-consent'
import CloneReferenceImages from './CloneReferenceImages.vue'
import CloneProductHint from './CloneProductHint.vue'
import ReferencePreviewImage from './ReferencePreviewImage.vue'
import { useDraftSession } from './draft-session'
import { message } from 'ant-design-vue'
import { api, uploadAsset, type Asset } from '../../api/client'
import { useAuthStore } from '../auth/auth-store'
import { cloneReferences, cloneParsing, cloneAssetKey, reconcileCloneSelection, trackCloneSelection, type CloneDraft, type CloneImportTask } from './clone-draft'
import { maxLinksPerCloneTask, productLinkCount, productLinks } from './clone-model'
const draft = defineModel<CloneDraft>({ required: true })
const emit = defineEmits<{ 'require-auth': []; busy: [boolean] }>()
const props=withDefaults(defineProps<{entry?:'single'|'batch'|'prompt_test'}>(),{entry:'single'})
const auth = useAuthStore(), uploading = ref(false), parsing = ref(false), historyOpen = ref(false), history = ref<Asset[]>([]), error = ref(''), preview = ref('')
const galleryOpen = ref(false), discardOpen = ref(false), gallerySelected = ref<string[]>([])
const retrying = ref(new Set<string>())
const session=useDraftSession(()=>auth.user?.id)
const references = computed(() => cloneReferences(draft.value))
const selectedProductIds = computed(() => new Set(draft.value.products.map(asset => asset.id)))
const active = computed(() => parsing.value || retrying.value.size > 0 || cloneParsing(draft.value))
const linkCount = computed(() => productLinkCount(draft.value.links))
const linkLimitExceeded = computed(() => linkCount.value > maxLinksPerCloneTask)
const linkCountId = useId()
let timer: ReturnType<typeof setTimeout> | undefined, stopped = false, revision = 0
const parseFailure = '解析失败，链接失效或者暂不支持该平台'
function patch(next: Partial<CloneDraft>) { if(stopped)return;draft.value = { ...draft.value, ...next, confirmed: false } }
function signedIn() { if (auth.isAuthenticated) return true; emit('require-auth'); return false }
function schedule() { if (timer) clearTimeout(timer); if (!stopped && cloneParsing(draft.value)) timer = setTimeout(poll, 1500) }
async function poll() {
  const current=session.checkpoint()
  const token = revision
  try {
    const imports = await Promise.all(draft.value.imports.map(async i => ['queued','running'].includes(i.status) ? (await api.get(`/clone/imports/${i.id}`)).data as CloneImportTask : i))
    if (token !== revision || stopped || !current()) return
    patch({ imports, selected: reconcileCloneSelection(draft.value, imports) })
  } catch { if (current() && !stopped && token === revision) error.value = parseFailure }
  if(current())schedule()
}
async function parse(confirmedVersion?: string) {
  if (!linkCount.value || linkLimitExceeded.value || !signedIn() || active.value || galleryOpen.value) return
  const taskId = draft.value.id
  const current=session.checkpoint()
  error.value = ''
  try {
    productLinks(draft.value.links)
    parsing.value = true; emit('busy', true)
    const consent = confirmedVersion || await confirmCloneImport()
    if (!consent || stopped || !current() || draft.value.id !== taskId) return
    const imports: CloneImportTask[] = (await api.post('/clone/imports/bulk', { links: draft.value.links, entry:props.entry, consent_version:consent })).data
    if (stopped || !current() || draft.value.id !== taskId) return
    revision++
    patch({ imports, selected: reconcileCloneSelection(draft.value, imports) })
    schedule()
  } catch { if (current() && !stopped && draft.value.id === taskId) error.value = parseFailure }
  finally { if(current()){parsing.value = false; emit('busy', false)} }
}
async function cancelLink(item:CloneImportTask){
 const current=session.checkpoint()
 try {
  const {data}=await api.post(`/clone/imports/${item.id}/cancel`)
  if(!current())return
  const imports=draft.value.imports.map(row=>row.id===item.id?data:row)
  revision++;patch({imports,selected:reconcileCloneSelection(draft.value,imports)});schedule()
 }catch{if(current())error.value=parseFailure}
}
async function retryUnbilled(item: CloneImportTask) {
  if (item.status !== 'failed' || !item.can_retry_unbilled || retrying.value.has(item.id) || galleryOpen.value || !signedIn()) return
  const draftId = draft.value.id
  const current=session.checkpoint()
  retrying.value.add(item.id)
  error.value = ''
  try {
    const { data } = await api.post<CloneImportTask>(`/clone/imports/${item.id}/retry-unbilled`)
    if (stopped || !current() || draft.value.id !== draftId) return
    const imports = draft.value.imports.map(row => row.id === item.id ? data : row)
    revision++
    patch({ imports, selected: reconcileCloneSelection(draft.value, imports) })
    schedule()
  } catch {
    // The failed row already shows the standard parsing message.
  } finally {
    if(current())retrying.value.delete(item.id)
  }
}
function selectionKeys(ids: string[]) { return new Set(references.value.filter(a=>ids.includes(a.id)).map(cloneAssetKey)) }
const selectedKeys = computed(()=>selectionKeys(draft.value.selected))
const galleryKeys = computed(()=>selectionKeys(gallerySelected.value))
const galleryDirty = computed(()=>draft.value.selected.length!==gallerySelected.value.length || draft.value.selected.some(id=>!gallerySelected.value.includes(id)))
function setSelection(selected: string[]) {
  if (selected.length===draft.value.selected.length && selected.every(id=>draft.value.selected.includes(id))) return
  patch({selected});void trackCloneSelection(draft.value)
}
function toggle(asset: Asset, inGallery = false) {
  const canonical=references.value.find(a=>cloneAssetKey(a)===cloneAssetKey(asset))
  if (!canonical) return
  const ids=inGallery ? gallerySelected.value : draft.value.selected
  const selected=ids.includes(canonical.id)?ids.filter(id=>id!==canonical.id):[...ids,canonical.id]
  if(inGallery) gallerySelected.value=selected; else setSelection(selected)
}
function openGallery() { if(active.value)return;gallerySelected.value=[...draft.value.selected];galleryOpen.value=true }
function closeGallery() { if(preview.value)return;if(galleryDirty.value)discardOpen.value=true;else galleryOpen.value=false }
function saveGallery() { setSelection([...gallerySelected.value]);discardOpen.value=false;galleryOpen.value=false }
function discardGallery() { discardOpen.value=false;galleryOpen.value=false }
function linkBusy(item: CloneImportTask) { return ['queued', 'running'].includes(item.status) }
async function restoreRetryEligibility() {
  const current=session.checkpoint()
  const token = revision
  const legacy = draft.value.imports.filter(item => item.status === 'failed'
    && ['EVERYINFRA_HTTP_200', 'EVERYINFRA_SERVICE_ERROR'].includes(item.error_code ?? ''))
  if (!legacy.length) return
  const results = await Promise.allSettled(legacy.map(item => api.get<CloneImportTask>(`/clone/imports/${item.id}`)))
  if (stopped || !current() || token !== revision) return
  const updated = new Map(results.flatMap(result => result.status === 'fulfilled' && typeof result.value.data?.can_retry_unbilled === 'boolean'
    ? [[result.value.data.id, result.value.data] as const] : []))
  if (updated.size) draft.value = { ...draft.value, imports: draft.value.imports.map(item => updated.get(item.id) ?? item) }
}
async function upload(event: Event) {
  if (!signedIn()) return
  const input = event.target as HTMLInputElement, files = Array.from(input.files || [])
  const taskId = draft.value.id
  const current=session.checkpoint()
  if (files.length + draft.value.products.length > 3) { message.warning('最多上传3张同一商品的不同角度或细节图'); input.value=''; return }
  uploading.value = true; emit('busy',true)
  try {
    for (const file of files) {
      const asset = await uploadAsset(file)
      if (stopped || !current() || draft.value.id !== taskId) break
      patch({ products: [...draft.value.products, asset] })
      await nextTick()
    }
  }
  catch(e) { if(current())error.value = e instanceof Error ? e.message : '上传失败' }
  finally { if(current()){uploading.value=false;emit('busy',false)};input.value='' }
}
async function openHistory() { if (uploading.value || !signedIn()) return;const current=session.checkpoint();try {const {data}=await api.get('/clone/assets');if(current()){history.value=data;historyOpen.value=true}}catch(e){if(current())error.value=String(e)} }
function toggleHistoryAsset(asset: Asset) {
  if (selectedProductIds.value.has(asset.id)) {
    patch({ products: draft.value.products.filter(product => product.id !== asset.id) })
    return
  }
  if (draft.value.products.length>=3) { message.warning('商品原图最多3张');return }
  patch({products:[...draft.value.products,asset]})
}
function move(index: number) { const products=[...draft.value.products];[products[index-1],products[index]]=[products[index]!,products[index-1]!];patch({products}) }
function editLinks(value: string) { draft.value = { ...draft.value, links: value } }
const supportedPlatforms=ref('读取中')
onMounted(async()=>{
  const current=session.checkpoint()
  schedule()
  void restoreRetryEligibility()
  try {
    const result=(await api.get('/clone/sites')).data as Record<string,string[]>
    if(!current())return
    const labels:Record<string,string>={amazon:'亚马逊',temu:'TEMU',taobao:'淘宝',tmall:'天猫',pinduoduo:'拼多多','1688':'1688',jd:'京东',aliexpress:'速卖通',ebay:'eBay',etsy:'Etsy',olx:'OLX',shopee:'Shopee',walmart:'Walmart'}
    supportedPlatforms.value=Object.entries(result).filter(([,domains])=>domains.length).map(([platform])=>labels[platform]||platform).join('、')||'暂无开放站点'
  } catch {
    if(current())supportedPlatforms.value='暂时无法读取'
  }
})
watch(() => draft.value.imports.map(i => `${i.id}:${i.status}`).join(','), schedule)
watch(() => draft.value.id, () => { session.invalidate();revision++;error.value='';uploading.value=false;parsing.value=false;historyOpen.value=false;history.value=[];retrying.value=new Set();galleryOpen.value=false;discardOpen.value=false;preview.value='';schedule();void restoreRetryEligibility() },{flush:'sync'})
watch(() => uploading.value || parsing.value || retrying.value.size > 0 || galleryOpen.value, value => emit('busy',value))
onBeforeUnmount(() => { stopped=true;revision++;if(timer)clearTimeout(timer) })
defineExpose({ parse })
</script>
<template>
  <div class="clone-source" :class="{ 'single-source':entry==='single', 'batch-task-body batch-source':entry==='batch' }">
    <section class="source-reference-section" :class="{ 'form-section':entry==='single' }">
      <div v-if="entry==='single'" class="section-title"><span>1</span><strong>参考链接</strong></div>
      <h3 v-else class="batch-field-title">{{ entry==='batch' ? '01 ' : '' }}参考链接</h3>
      <textarea :value="draft.links" :disabled="active || galleryOpen" aria-label="参考链接" :aria-describedby="linkCountId" :aria-invalid="linkLimitExceeded || undefined" placeholder="粘贴商品链接，多个链接用换行、逗号或分号分隔" @input="editLinks(($event.target as HTMLTextAreaElement).value)" />
      <p :id="linkCountId" :class="linkLimitExceeded ? 'source-error' : 'source-help'" aria-live="polite">
        <template v-if="linkLimitExceeded">已填 {{ linkCount }} 条链接，每个任务最多解析 {{ maxLinksPerCloneTask }} 条，请分批提交。</template>
        <template v-else>已填 {{ linkCount }} / {{ maxLinksPerCloneTask }} 条链接</template>
      </p>
      <button class="secondary-action clone-parse" :disabled="active || galleryOpen || !linkCount || linkLimitExceeded" @click="parse()"><LinkOutlined />{{ active ? '解析中…' : '解析参考链接' }}</button>
      <details class="source-support"><summary>支持的站点</summary><p>{{ supportedPlatforms }}</p></details>
    <template v-if="draft.imports.length">
      <div class="source-gallery-toolbar"><span>已选 {{ draft.selected.length }} / {{ references.length }} 张参考图</span><div><button :disabled="active" @click="setSelection(references.map(a=>a.id))">全选</button><button :disabled="active" @click="setSelection([])">清空选择</button><button :disabled="active || !references.length" @click="openGallery">展开图库</button></div></div>
      <div class="source-link-scroll" aria-label="链接图片列表" tabindex="0">
        <section v-for="(item,index) in draft.imports" :key="item.id" class="source-link-status">
          <header class="source-link-header">
            <h3><a :href="item.source_url" target="_blank" rel="noopener noreferrer" :title="item.title || undefined">{{ item.title || `商品 ${index + 1}` }}</a></h3>
            <button v-if="linkBusy(item)" type="button" @click="cancelLink(item)">取消解析</button>
            <button v-else-if="item.status === 'failed' && item.can_retry_unbilled" type="button" class="source-retry" :disabled="retrying.has(item.id) || galleryOpen" aria-label="重试解析" title="重试解析" @click="retryUnbilled(item)"><ReloadOutlined :spin="retrying.has(item.id)" /></button>
          </header>
          <CloneReferenceImages v-if="item.assets.length" :assets="item.assets" :variant-options="item.variant_options" :selected-keys="selectedKeys" :disabled="linkBusy(item)" :compact="entry==='batch'" @toggle="toggle($event)" @preview="preview=$event" />
          <p v-else class="source-help">{{ linkBusy(item) ? '正在获取商品图片…' : item.status === 'cancelled' ? '已取消' : parseFailure }}</p>
        </section>
      </div>
      <p v-if="entry==='batch' && draft.imports.length>2" class="source-more-links">共 {{ draft.imports.length }} 个链接 · 向下滚动查看更多</p>
      <p v-if="references.length" class="source-help">低清预览，仅供创作参考。原图请至来源页面查看。</p>
    </template>
    </section>
    <section class="source-product-section" :class="{ 'form-section':entry==='single' }">
      <div v-if="entry==='single'" class="section-title"><span>2</span><strong>商品原图（选填）</strong><CloneProductHint /><em>最多3张</em></div>
      <div v-else class="source-product-heading">
        <h3 class="batch-field-title">{{ entry==='batch' ? '02 ' : '' }}商品原图（选填）<CloneProductHint /><small class="source-product-limit">最多3张</small></h3>
        <button v-if="entry==='batch'" type="button" :disabled="uploading" @click="openHistory">历史图片</button>
      </div>
      <div class="source-product-toolbar">
        <div>
          <p class="source-help source-product-hint">不上传时，保留参考图中的商品。</p>
        </div>
        <button v-if="entry!=='batch'" type="button" :disabled="uploading" @click="openHistory">历史图片</button>
      </div>
      <div class="source-images source-product-images" :class="{ 'batch-upload-box': entry==='batch', 'source-product-empty': !draft.products.length }">
        <div v-for="(asset,index) in draft.products" :key="asset.id" class="source-product-card">
          <button type="button" class="source-product-preview" @click="preview=asset.url"><img :src="asset.url" alt="商品原图" /></button>
          <div class="source-product-actions">
            <span v-if="index === 0">主图</span>
            <button v-else type="button" @click="move(index)">前移</button>
            <button type="button" @click="patch({products:draft.products.filter(a=>a.id!==asset.id)})">移除</button>
          </div>
        </div>
        <label v-if="draft.products.length<3" class="source-upload" :class="{ 'source-upload-empty':entry==='single'&&!draft.products.length, 'batch-upload-trigger':entry==='batch' }">
          <CloudUploadOutlined />
          <span class="source-upload-copy"><b>{{ uploading ? '上传中…' : '点击上传商品图' }}</b><small>JPG / PNG / WebP</small></span>
          <input type="file" aria-label="上传商品原图" multiple accept="image/jpeg,image/png,image/webp" :disabled="uploading" @change="upload" />
        </label>
      </div>
    </section>
    <p v-if="error" role="alert" class="source-error">{{ error }}</p>
    <a-modal v-model:open="historyOpen" title="选择同一商品原图（最多3张）" :footer="null">
      <div v-if="history.length" class="source-images">
        <button v-for="(asset, index) in history" :key="asset.id" type="button" class="source-history-image"
          :class="{ chosen: selectedProductIds.has(asset.id) }"
          :aria-label="`商品图 ${index + 1}`" :aria-pressed="selectedProductIds.has(asset.id)" @click="toggleHistoryAsset(asset)">
          <img :src="asset.url" alt="" />
          <span v-if="selectedProductIds.has(asset.id)" class="source-history-check" aria-hidden="true">✓</span>
        </button>
      </div>
      <p v-else>暂无上传过的商品原图</p>
      <p>已选 {{ draft.products.length }} / 3 张</p>
    </a-modal>
    <a-modal :open="galleryOpen" title="参考图库" width="1120px" :mask-closable="false" :keyboard="!preview && !discardOpen" :z-index="1100" @cancel="closeGallery">
      <div class="source-gallery-toolbar"><span>已选 {{ gallerySelected.length }} / {{ references.length }} 张参考图</span><div><button @click="gallerySelected=references.map(a=>a.id)">全选</button><button @click="gallerySelected=[]">清空选择</button></div></div>
      <div class="source-gallery-body">
        <template v-for="(item,index) in draft.imports" :key="item.id">
          <section v-if="item.assets.length" class="source-link-status">
            <h3><a :href="item.source_url" target="_blank" rel="noopener noreferrer">{{ item.title || `商品 ${index + 1}` }}</a></h3>
            <CloneReferenceImages :assets="item.assets" :variant-options="item.variant_options" :selected-keys="galleryKeys" grid @toggle="toggle($event,true)" @preview="preview=$event" />
          </section>
        </template>
      </div>
      <template #footer><div class="source-gallery-footer"><span>已选 {{ gallerySelected.length }} 张</span><button class="secondary-action" @click="closeGallery">取消</button><button class="primary-action" @click="saveGallery">保存选择</button></div></template>
    </a-modal>
    <a-modal :open="discardOpen" title="参考图选择已更改，是否保存？" centered width="460px"
      :mask-closable="false" :z-index="1200" @cancel="discardOpen=false">
      <p>保存后将同步当前商品所有链接的参考图选择。</p>
      <template #footer>
        <div class="source-discard-actions">
          <button type="button" class="secondary-action" @click="discardOpen=false">继续编辑</button>
          <button type="button" class="secondary-action" @click="discardGallery">不保存</button>
          <button type="button" class="primary-action" @click="saveGallery">保存并关闭</button>
        </div>
      </template>
    </a-modal>
    <a-modal :open="Boolean(preview)" :z-index="1300" title="图片预览" :footer="null" @cancel="preview=''"><ReferencePreviewImage :src="preview" alt="预览" :watermark="preview.includes('/reference-preview/')" /></a-modal>
  </div>
</template>
<style scoped>


.clone-source{min-width:0;max-width:100%}.clone-source h3{font-size:14px;margin:0 0 12px}.clone-source:not(.single-source)>.source-reference-section{margin-bottom:20px}.source-reference-section,.source-product-section{min-width:0}
.source-product-limit{margin-inline-start:8px;font-size:11px;font-weight:400;color:#737b8c}.source-gallery-toolbar + .source-link-scroll{margin-top:8px}
.clone-source textarea{display:block;width:100%;min-height:88px;box-sizing:border-box;border:1px solid #e1e3e8;border-radius:8px;padding:10px 11px;background:#fff;color:#2c3037;font:inherit;font-size:12px;line-height:1.65;resize:vertical}.clone-source textarea:focus-visible{outline:none;border-color:var(--purple,#6c5ce7);box-shadow:0 0 0 3px #6c5ce712}.clone-source textarea::placeholder{color:#a0a5ae}
.clone-parse{display:flex;align-items:center;justify-content:center;gap:6px;width:100%;margin-top:9px;font-size:12px;font-weight:600}.clone-parse:disabled{opacity:.5;cursor:not-allowed}.source-support{margin-top:11px;font-size:11px;color:#8b929e;line-height:1.65}.source-support summary{width:fit-content;cursor:pointer}.source-support summary:hover{color:var(--purple,#6c5ce7)}.source-support p{margin:8px 0 0;overflow-wrap:anywhere}
.source-help{font-size:11px;color:#969ca6;line-height:1.6;margin:9px 0}.source-product-toolbar{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;margin:-3px 0 10px}.source-product-toolbar .source-help{margin:0}.source-product-toolbar button{flex-shrink:0;font-size:11px;color:var(--purple,#6c5ce7);padding:0}.source-product-hint{margin:8px 0 0}
.source-images{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;max-height:330px;overflow:auto}.source-images>div,.source-images>button{border:1px solid #e7e9ef;padding:4px;border-radius:9px;min-width:0}.source-images img{width:100%;height:95px;object-fit:contain;display:block}.source-product-preview{width:100%;padding:0;cursor:zoom-in}.source-product-actions{display:flex;align-items:center;justify-content:space-between;gap:4px;padding:5px 2px 2px;white-space:nowrap}.source-product-actions span{font-size:10px;color:#8b929e}.source-product-actions button{font-size:10px;color:var(--purple,#6c5ce7);padding:0}.source-images>button{cursor:pointer}
.source-history-image{position:relative}.source-images>.source-history-image.chosen{border-color:#8873ff;box-shadow:inset 0 0 0 1px #8873ff;background:#f7f4ff}.source-history-check{position:absolute;top:6px;left:6px;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;background:#7661ff;color:#fff;font-size:13px}
.source-upload{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;border:1px dashed #c8c2f4;border-radius:12px;color:var(--purple,#6c5ce7);background:#faf9ff;min-height:110px;cursor:pointer;box-sizing:border-box}.source-upload-empty{grid-column:1/-1;height:126px}.source-upload>.anticon{font-size:26px}.source-upload b{font-size:12px;color:#4e5969;font-weight:600}.source-upload small{font-size:10px;color:#a2a8b2}.source-upload input{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}.source-upload:has(input:focus-visible){outline:2px solid var(--purple,#6c5ce7);outline-offset:-2px}.source-upload:has(input:disabled){opacity:.5;cursor:wait}
.source-error{font-size:12px;color:#b83950}.single-source>.source-error{margin:12px 22px}.source-link-scroll{max-height:392px;overflow-y:auto;overflow-x:hidden;overscroll-behavior-y:contain;scrollbar-gutter:stable;min-width:0;border:1px solid #e8e9ef;border-radius:10px;padding:0 9px;scrollbar-width:thin}
.source-link-status{font-size:12px;overflow-wrap:anywhere;border-bottom:1px solid #eee;padding:8px 0;min-width:0}.source-link-status:last-child{border-bottom:0}.source-link-status a{color:#737b8c}.source-link-header{display:flex;align-items:center;gap:6px;min-width:0}.source-link-header h3{flex:1;min-width:0;margin:0 0 4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.source-link-header button{flex-shrink:0;font-size:12px;color:var(--purple,#6c5ce7)}
.source-retry{display:grid;place-items:center;width:28px;height:28px;padding:0;border:1px solid #e6e1f5;border-radius:7px;background:#f7f6fc}.source-retry:disabled{opacity:.5;cursor:wait}
.source-gallery-toolbar{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;font-size:11px;color:#737b8c;margin-top:12px}.source-gallery-toolbar>div{display:flex;gap:10px}.source-gallery-toolbar button{font-size:11px;color:var(--purple,#6c5ce7);padding:0}.source-gallery-toolbar button:disabled{opacity:.45;cursor:not-allowed}.source-gallery-body{max-height:60vh;overflow-y:auto;overscroll-behavior:contain;padding-right:8px}.source-gallery-body .source-link-status{min-height:0;padding:12px 0}.source-gallery-body h3{margin:0 0 6px;font-size:14px;overflow-wrap:anywhere}.source-gallery-footer{display:flex;align-items:center;justify-content:flex-end;gap:12px}.source-gallery-footer>span{margin-right:auto;font-size:13px;color:#737b8c}
@media(max-width:760px){.source-link-scroll{max-height:min(392px,60vh)}}
.single-source textarea { min-height: 68px; background: #f7f7f9; }
.single-source .clone-parse { width: fit-content; background: transparent; border: 0; padding: 3px 0; color: var(--purple); }
.single-source .source-upload-empty { height: 68px; min-height: 68px; flex-direction: row; gap: 8px; }
.source-upload-copy { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.source-discard-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.source-discard-actions > button { height: 34px; padding: 0 10px; font-size: 12px; white-space: nowrap; }

.source-product-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.source-product-heading h3 { display: flex; align-items: center; flex-wrap: wrap; }
.source-product-heading > button { flex-shrink: 0; padding: 0; color: var(--purple, #6c5ce7); font-size: 11px; }
.batch-task-body.batch-source { --source-link-row-height: 84px; --source-link-rows: 3; --source-thumb-size: 48px; --source-thumb-strip: 60px; align-items: stretch; gap: 14px; }
.clone-source.batch-source > .source-reference-section { margin-bottom: 0; }
.batch-source > .source-reference-section, .batch-source > .source-product-section { box-sizing: border-box; min-width: 0; margin: 0; padding: 10px; border: 1px solid #e1e3ef; border-radius: 10px; background: #fafaff; }
.batch-source > .source-product-section { display: flex; flex-direction: column; }
.batch-source h3 { display: flex; align-items: center; min-height: 20px; margin: 0 0 8px; color: #424858; font-size: 13px; font-weight: 700; }
.batch-source .source-product-heading { min-height: 20px; margin-bottom: 8px; }
.batch-source .source-product-heading h3 { margin: 0; }
.batch-source .source-product-limit { font-size: 11px; }
.batch-source textarea { height: 48px; min-height: 48px; overflow-y: auto; resize: none; background: #f1f2f7; border-color: #e1e4eb; font-size: 12px; }
.batch-source .source-reference-section > .source-help, .batch-source .source-reference-section > .source-error { margin: 5px 0; }
.batch-source .clone-parse { height: 30px; margin-top: 4px; border: 0; background: #eeeaff; color: #7561e3; }
.batch-source .source-support { margin-top: 6px; }
.batch-source .source-gallery-toolbar { margin-top: 8px; gap: 4px; }
.batch-source .source-gallery-toolbar > div { gap: 8px; }
.batch-source .source-link-scroll { box-sizing: border-box; height: calc(var(--source-link-rows) * var(--source-link-row-height) + 2px); max-height: none; margin-top: 6px; padding: 0 8px; background: #fff; scrollbar-width: thin; }
.batch-source .source-link-status { box-sizing: border-box; height: var(--source-link-row-height); min-height: var(--source-link-row-height); padding: 4px 0; overflow: hidden; }
.batch-source .source-link-header { height: 20px; }
.batch-source .source-link-header h3 { display: block; height: 20px; min-height: 0; margin: 0; font-size: 12px; line-height: 20px; }
.batch-source .source-link-header button { height: 20px; font-size: 11px; }
.batch-source .source-link-header .source-retry { width: 22px; padding: 0; border-radius: 5px; }
.batch-source .source-link-status > .source-help { display: flex; align-items: center; height: 60px; margin: 0; }
.source-more-links { margin: 5px 0 0; text-align: center; color: #8b93a2; font-size: 11px; }
.batch-source .source-product-images { box-sizing: border-box; flex: 1; height: auto; min-height: 180px; max-height: none; padding: 12px; grid-template-columns: repeat(3, minmax(0, 1fr)); align-content: center; align-items: center; gap: 8px; background: #f5f5fa; }
.batch-source .source-product-images.source-product-empty { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); align-content: stretch; }
.batch-source .source-product-images > .source-upload { width: 100%; min-width: 0; min-height: 110px; height: auto; grid-column: auto; grid-row: auto; border: 0; border-radius: 8px; background: transparent; color: #9181c8; }
.batch-source .source-product-images > .source-upload:only-child { width: 100%; height: 100%; min-height: 180px; }
.batch-source .source-upload > .anticon { font-size: 34px; }
.batch-source .source-upload b { color: #6d6195; font-size: 14px; font-weight: 700; }
.batch-source .source-upload small { color: #949aab; font-size: 11px; }
.batch-source .source-product-toolbar { margin: 0 0 10px; }
.batch-source .source-product-actions { flex-wrap: wrap; }
.batch-source > .source-error { grid-column: 1 / -1; margin: 0; }
@media (max-height: 850px) {
  .batch-task-body.batch-source { --source-link-rows: 2; }
}
@media (max-height: 700px) {
  .batch-task-body.batch-source { --source-link-row-height: 72px; --source-thumb-size: 40px; --source-thumb-strip: 52px; }
  .batch-source > .source-reference-section, .batch-source > .source-product-section { padding: 6px; }
  .batch-source textarea { height: 36px; min-height: 36px; padding: 4px 8px; }
  .batch-source h3, .batch-source .source-product-heading { margin-bottom: 4px; }
  .batch-source .source-reference-section > .source-help { margin: 2px 0; }
  .batch-source .clone-parse { height: 26px; }
  .batch-source .source-support { margin-top: 2px; }
  .batch-source .source-gallery-toolbar { margin-top: 2px; }
  .batch-source .source-link-status { padding: 0; }
  .batch-source .source-link-status > .source-help { height: 52px; }
}
@media (max-width: 860px) { .batch-source { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 480px) {
  .batch-source > .source-reference-section, .batch-source > .source-product-section { padding: 10px; }
  .batch-source .source-product-images:not(.source-product-empty) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
