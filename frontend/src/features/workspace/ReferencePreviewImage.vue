<script setup lang="ts">
import { ref, watch } from 'vue'
const props = withDefaults(defineProps<{ src: string; alt?: string; watermark?: boolean; compact?: boolean }>(), { alt: '参考图', watermark: true })
const failed = ref(false)
watch(() => props.src, () => { failed.value = false })
</script>

<template>
  <div class="reference-preview-frame" :class="{ 'reference-preview-compact': compact }">
    <p v-if="failed" class="reference-preview-unavailable" role="status">预览暂不可用</p>
    <img v-else :src="src" :alt="alt" @error="failed=true" />
    <p v-if="watermark" class="reference-preview-watermark">创作参考预览 · 无原图下载</p>
  </div>
</template>

<style scoped>
.reference-preview-frame { position: relative; display: grid; place-items: center; min-width: 0; min-height: 160px; background: #f3f4f6; }
.reference-preview-frame > img { display: block; width: 100%; max-height: 65vh; object-fit: contain; }
.reference-preview-watermark { position: absolute; bottom: 8px; left: 50%; transform: translateX(-50%); white-space: nowrap; margin: 0; padding: 8px 12px; text-align: center; background: #24212bcc; color: white; border-radius: 8px; font-size: 12px; pointer-events: none; }
.reference-preview-unavailable { padding: 24px; color: #8b93a2; }
.reference-preview-compact { width: 220px; min-height: 120px; }
.reference-preview-compact > img { max-height: 180px; }
.reference-preview-compact .reference-preview-watermark { bottom: 4px; padding: 4px 6px; font-size: 10px; }
</style>
