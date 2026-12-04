<script setup lang="ts">
import { RocketOutlined } from '@ant-design/icons-vue'

defineProps<{ open: boolean; businessLabel: string; description: string; compact?: boolean }>()
const emit = defineEmits<{ 'update:open': [boolean] }>()
</script>

<template>
  <a-modal :open="open" :footer="null" width="1180px" :wrap-class-name="compact ? 'batch-hosting-modal-wrap clone-hosting-modal-wrap' : 'batch-hosting-modal-wrap'" @update:open="emit('update:open', $event)">
    <template #title>
      <div class="batch-modal-title"><span><RocketOutlined />批量生成托管</span><em>{{ businessLabel }}</em></div>
    </template>
    <div class="batch-modal-toolbar"><slot name="toolbar" /></div>
    <slot name="notice" />
    <div class="batch-business-lock">
      <i><RocketOutlined /></i>
      <div><b>{{ businessLabel }}批量生成</b><span>{{ description }}</span></div>
    </div>
    <slot />
  </a-modal>
</template>

<style scoped>
.batch-modal-toolbar { flex-wrap: wrap; }
.batch-modal-toolbar :slotted(button) { flex-shrink: 0; white-space: nowrap; }
:global(.batch-hosting-modal-wrap.clone-hosting-modal-wrap .ant-modal) { top: 12px; padding-bottom: 12px; }
:global(.batch-hosting-modal-wrap.clone-hosting-modal-wrap .ant-modal-body) { max-height: calc(100dvh - 86px); padding: 12px 16px 80px; }
</style>
