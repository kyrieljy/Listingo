<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { EyeOutlined } from '@ant-design/icons-vue'
import ReferencePreviewImage from './ReferencePreviewImage.vue'
import { cloneReferencePreviewUrl } from './clone-result-reference'
import { cloneReferencePlacement } from './clone-reference-placement'

const props = defineProps<{ referenceId: string | null; disabled: boolean }>()
const emit = defineEmits<{ preview: [] }>()
const visible = ref(false)
const position = ref({ left: '0px', top: '0px', width: '244px', height: '244px', '--reference-hover-image-height': '188px' })
function close() { visible.value = false }
function show(event: Event) {
  if (props.disabled) return
  const button = event.currentTarget as HTMLElement
  const image = button.closest('.result-card')?.querySelector('.result-image-frame')?.getBoundingClientRect()
  if (!image) return
  const placement = cloneReferencePlacement(button.getBoundingClientRect(),image,{width:window.innerWidth,height:window.innerHeight})
  if (!placement) return
  const { left,top,width,height } = placement
  position.value = { left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px`, '--reference-hover-image-height': `${height - 56}px` }
  visible.value = true
}
watch(visible, open => {
  window[open ? 'addEventListener' : 'removeEventListener']('scroll', close, true)
  window[open ? 'addEventListener' : 'removeEventListener']('resize', close)
})
onBeforeUnmount(() => { window.removeEventListener('scroll',close,true); window.removeEventListener('resize',close) })
</script>

<template>
  <button aria-label="预览" :disabled="disabled" @mouseenter="show" @mouseleave="close" @focus="show" @blur="close" @click="close();emit('preview')"><EyeOutlined /></button>
  <Teleport to="body">
    <div v-if="visible" class="clone-reference-hover" :style="position" role="tooltip">
      <b>对应参考图</b>
      <ReferencePreviewImage v-if="referenceId" :src="cloneReferencePreviewUrl(referenceId)" compact />
      <p v-else>参考图信息暂不可用</p>
    </div>
  </Teleport>
</template>

<style scoped>
.clone-reference-hover { box-sizing: border-box; position: fixed; z-index: 1070; display: flex; flex-direction: column; gap: 6px; padding: 12px; border: 1px solid #ececf2; border-radius: 10px; background: #fff; box-shadow: 0 6px 24px #0002; pointer-events: none; }
.clone-reference-hover > b { flex-shrink: 0; font-size: 13px; color: #1f2329; }
.clone-reference-hover :deep(.reference-preview-frame) { width: 100%; height: var(--reference-hover-image-height); min-height: 0; }
.clone-reference-hover :deep(.reference-preview-frame > img) { max-height: var(--reference-hover-image-height); }
</style>
