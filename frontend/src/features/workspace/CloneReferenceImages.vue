<script setup lang="ts">
import { computed, ref } from 'vue'
import { SearchOutlined } from '@ant-design/icons-vue'
import type { Asset } from '../../api/client'
import { cloneAssetKey } from './clone-draft'
const props = defineProps<{ assets: Asset[]; variantOptions?: string[] | null; selectedKeys: Set<string>; grid?: boolean; disabled?: boolean; compact?: boolean }>()
const variant = ref('')
const failed = ref(new Set<string>())
const previewUrl = (asset: Asset) => `/api/v1/clone/reference-preview/${asset.id}`
const availableLabels = computed(() => new Set(props.assets.flatMap(asset => asset.variant_labels || [])))
const filterOptions = computed(() => (props.variantOptions ?? []).filter(label => availableLabels.value.has(label)))
const showFilter = computed(() => filterOptions.value.length > 1 || (
  filterOptions.value.length === 1 && props.assets.some(asset => !asset.variant_labels?.includes(filterOptions.value[0]!))
))
const visibleAssets = computed(() => showFilter.value && filterOptions.value.includes(variant.value)
  ? props.assets.filter(asset => asset.variant_labels?.includes(variant.value))
  : props.assets)

const emit = defineEmits<{ toggle: [asset: Asset]; preview: [url: string] }>()
</script>
<template>
  <div v-if="showFilter && !compact" class="field-grid reference-variant-filter">
    <label>
      规格筛选
      <select v-model="variant" :disabled="disabled">
        <option value="">全部图片</option>
        <option v-for="label in filterOptions" :key="label" :value="label">{{ label }}</option>
      </select>
    </label>
  </div>
  <div class="reference-images" :class="{ grid, compact }">
    <label v-if="showFilter && compact" class="reference-inline-filter">规格筛选
      <select v-model="variant" :disabled="disabled" aria-label="规格筛选">
        <option value="">全部图片</option>
        <option v-for="label in filterOptions" :key="label" :value="label">{{ label }}</option>
      </select>
    </label>
    <div v-for="(asset,index) in visibleAssets" :key="asset.id" class="reference-card" :class="{ chosen:selectedKeys.has(cloneAssetKey(asset)) }">
      <button type="button" class="reference-select" :disabled="disabled" :aria-pressed="selectedKeys.has(cloneAssetKey(asset))" :aria-label="`${selectedKeys.has(cloneAssetKey(asset)) ? '取消选择' : '选择'}参考图 ${index+1}`" @click="emit('toggle',asset)">
        <img v-if="!failed.has(asset.id)" :src="previewUrl(asset)" alt="预览参考图" loading="lazy" @error="failed.add(asset.id)" /><span v-else class="preview-placeholder">预览暂不可用</span>
        <span class="selection-mark" aria-hidden="true">{{ selectedKeys.has(cloneAssetKey(asset)) ? '✓' : '' }}</span>
      </button>
      <button type="button" class="reference-zoom" :aria-label="`放大参考图 ${index+1}`" title="放大预览" @click.stop="emit('preview',previewUrl(asset)+'?original=true')"><SearchOutlined /></button>
    </div>
  </div>
</template>
<style scoped>
.reference-variant-filter{grid-template-columns:minmax(0,1fr);max-width:320px;margin:8px 0}.reference-variant-filter label{flex-direction:row;align-items:center;gap:8px;white-space:nowrap}.reference-variant-filter select{flex:1;min-width:0;width:0;text-overflow:ellipsis}
.reference-images{display:flex;gap:8px;overflow-x:auto;overflow-y:hidden;min-width:0;padding:3px 2px 9px;overscroll-behavior-x:contain;scrollbar-width:thin}
.reference-card{position:relative;flex:0 0 108px;min-width:0;border:2px solid #e7e5f0;border-radius:9px;background:white;overflow:hidden}
.reference-card.chosen{border-color:#8873ff;background:#f7f4ff}.reference-select{display:block;width:100%;padding:5px;border:0;background:transparent;cursor:pointer}.reference-select:disabled{cursor:wait}.reference-select img{display:block;width:100%;height:98px;object-fit:contain}
.selection-mark{position:absolute;top:5px;left:5px;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;border:1px solid #b7aecf;background:#fff;color:#fff;font-size:13px}.chosen .selection-mark{background:#7661ff;border-color:#7661ff}
.reference-zoom{position:absolute;right:5px;bottom:5px;display:grid;place-items:center;width:28px;height:28px;border:1px solid #ddd9ee;border-radius:7px;background:#fffffff2;color:#6250ce;cursor:zoom-in;box-shadow:0 1px 4px #0001}.reference-select:focus-visible,.reference-zoom:focus-visible{outline:3px solid #7661ff;outline-offset:-3px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));overflow:visible}.grid .reference-card{width:auto}.grid .reference-select img{height:140px}
.compact { box-sizing: border-box; height: var(--source-thumb-strip, 60px); gap: 6px; padding: 2px 0 10px; }
.compact .reference-card { box-sizing: border-box; flex-basis: var(--source-thumb-size, 48px); width: var(--source-thumb-size, 48px); height: var(--source-thumb-size, 48px); border-radius: 6px; }
.compact .reference-select { height: calc(var(--source-thumb-size, 48px) - 4px); padding: 0; }
.compact .reference-select img { width: calc(var(--source-thumb-size, 48px) - 4px); height: calc(var(--source-thumb-size, 48px) - 4px); }
.compact .selection-mark { top: 2px; left: 2px; width: 14px; height: 14px; font-size: 10px; }
.compact .reference-zoom { right: 2px; bottom: 2px; width: 16px; height: 16px; border-radius: 4px; font-size: 10px; }
.reference-inline-filter { display: flex; flex: 0 0 96px; flex-direction: column; justify-content: center; gap: 3px; height: var(--source-thumb-size, 48px); color: #737b8c; font-size: 11px; }
.reference-inline-filter select { width: 96px; min-width: 0; height: 26px; border: 1px solid #e1e3e8; border-radius: 5px; background: #f7f8fb; font: inherit; }
@media(max-height:700px){.compact .reference-zoom{width:14px;height:14px;font-size:9px}}
@media(max-width:600px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.grid .reference-select img{height:115px}}
</style>
