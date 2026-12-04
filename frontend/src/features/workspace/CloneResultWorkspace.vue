<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CloseOutlined, ThunderboltOutlined } from '@ant-design/icons-vue'
import { batchSelectionDownloadUrl, generationDownloadUrl, type DownloadFormat, type Job, type JobItem } from '../../api/client'
import { useAuthStore } from '../auth/auth-store'
import ResultGrid from './ResultGrid.vue'
import WatermarkDownloadMenu from './WatermarkDownloadMenu.vue'
import CloneReferenceHover from './CloneReferenceHover.vue'
import { cloneResultReferenceId } from './clone-result-reference'

const props = defineProps<{
  jobs: Job[]
  batchItemIds?: string[]
  batchNames?: Record<string, string>
  includeWatermark: boolean
  busy: boolean
}>()
const emit = defineEmits<{
  action: [action: 'preview' | 'edit' | 'text-edit' | 'script', item: JobItem]
  retry: [item: JobItem]
  retryAll: []
  cancel: []
  upgrade: []
  'update:includeWatermark': [value: boolean]
}>()
const auth = useAuthStore()
const selected = ref<string[]>([])
const isBatch = computed(() => Boolean(props.batchItemIds?.length))
const firstJob = computed(() => props.jobs[0])
const scope = computed(() => isBatch.value ? `batch:${props.batchItemIds?.join(',')}` : firstJob.value?.id)
const items = computed(() => props.jobs.flatMap(job => job.items))
const successfulIds = computed(() => items.value.filter(item => item.status === 'succeeded' && item.versions.some(version => version.url)).map(item => item.id))
const allSelected = computed(() => successfulIds.value.length > 0 && successfulIds.value.every(id => selected.value.includes(id)))
const hasFailed = computed(() => items.value.some(item => item.status === 'failed'))
const processing = computed(() => props.jobs.some(job => ['queued', 'running', 'cancelling'].includes(job.status)))
const statusLabel = computed(() => {
  if (processing.value) return '任务处理中'
  if (hasFailed.value) return successfulIds.value.length ? '部分图片生成失败，可重试' : '任务失败'
  if (items.value.some(item => item.status === 'cancelled')) return successfulIds.value.length ? '任务已部分取消' : '任务已取消'
  return '复刻已生成'
})

watch([scope, successfulIds], ([nextScope, ids], [previousScope, previousIds]) => {
  if (nextScope !== previousScope) {
    selected.value = [...ids]
    return
  }
  selected.value = ids.filter(id => selected.value.includes(id) || !previousIds?.includes(id))
}, { immediate: true })

function toggle(id: string) {
  if (!successfulIds.value.includes(id)) return
  selected.value = selected.value.includes(id) ? selected.value.filter(value => value !== id) : [...selected.value, id]
}

function download(format: DownloadFormat) {
  if (!selected.value.length || !firstJob.value) return
  const url = isBatch.value
    ? batchSelectionDownloadUrl('clone', props.batchItemIds!, selected.value, format, props.includeWatermark)
    : generationDownloadUrl(firstJob.value.id, selected.value, format, props.includeWatermark)
  window.open(url, '_blank', 'noopener')
}
</script>

<template>
  <div class="result-workspace clone-result-workspace" :class="{ 'batch-clone-workspace': isBatch }">
    <div class="result-toolbar" :class="{ 'batch-result-toolbar': isBatch }">
      <div>
        <span class="success-dot" :class="{ failed: hasFailed && !successfulIds.length, warning: processing || (hasFailed && successfulIds.length) }" />
        <span class="result-status-text"><strong>{{ isBatch ? '批量历史结果' : statusLabel }}</strong><small v-if="isBatch">{{ jobs.length }} 个商品任务 · {{ successfulIds.length }} 张成功图</small><small v-else>{{ items.length }} 张 · {{ firstJob?.dry_run ? 'Dryrun' : 'Live' }}</small></span>
      </div>
      <div class="clone-result-tools">
        <button v-if="!isBatch && processing" type="button" class="secondary-action cancel-action" :disabled="busy || firstJob?.status === 'cancelling'" @click="emit('cancel')"><CloseOutlined />{{ firstJob?.status === 'cancelling' ? '取消中' : '取消任务' }}</button>
        <button v-if="!isBatch && hasFailed" type="button" class="secondary-action retry-all" :disabled="busy || processing" @click="emit('retryAll')"><ThunderboltOutlined />重试失败项</button>
        <button type="button" class="secondary-action" :disabled="!successfulIds.length" @click="selected = allSelected ? [] : [...successfulIds]">{{ allSelected ? '取消全选' : '全选成功项' }}</button>
        <WatermarkDownloadMenu
          :selected-count="selected.length" :include-watermark="includeWatermark"
          :can-export-without-watermark="auth.canExportWithoutWatermark" :account-id="auth.user?.id"
          :acknowledgement-saved="auth.user?.watermarkAcknowledged" :save-acknowledgement="auth.acknowledgeWatermark"
          :options="[{ format: 'zip', label: isBatch ? '下载批量结果 ZIP' : '下载图片 ZIP' }, { format: 'long_image', label: '下载长拼图 PNG' }]"
          @update:include-watermark="emit('update:includeWatermark', $event)" @download="download" @upgrade="emit('upgrade')"
        />
      </div>
    </div>
    <section v-for="(job, index) in jobs" :key="job.id" class="clone-result-group" :class="{ 'batch-result-group': isBatch }">
      <header v-if="isBatch">
        <div>
          <b>{{ batchNames?.[job.id] || `商品任务 ${index + 1}` }}</b>
          <span>{{ job.items.filter(item => item.status === 'succeeded').length }}/{{ job.items.length }} 图完成 · {{ job.items.filter(item => item.status === 'failed').length }} 图失败</span>
        </div>
      </header>
      <p v-if="job.error" class="clone-result-error" role="alert">{{ job.error }}</p>
      <ResultGrid :items="job.items" :selected="selected" :show-script="auth.isAdmin" :show-watermark="includeWatermark"
        :aspect-ratio="String(job.params.aspect_ratio || '')" one-based-index
        :retry-disabled="busy || ['queued', 'running', 'cancelling'].includes(job.status)"
        @toggle="toggle" @preview="emit('action', 'preview', $event)" @edit="emit('action', 'edit', $event)"
        @text-edit="emit('action', 'text-edit', $event)" @script="emit('action', 'script', $event)" @retry="emit('retry', $event)">
        <template #preview-action="{ item, disabled, preview }">
          <CloneReferenceHover :reference-id="cloneResultReferenceId(job,item)" :disabled="disabled" @preview="preview" />
        </template>
      </ResultGrid>
    </section>
  </div>
</template>

<style scoped>
.clone-result-tools { flex-wrap: wrap; justify-content: flex-end; }
.clone-result-group + .clone-result-group { margin-top: 24px; }
.clone-result-error { color: #bc394b; }
.batch-clone-workspace { display: block; }
.batch-clone-workspace .clone-result-group + .clone-result-group { margin-top: 18px; }
</style>
