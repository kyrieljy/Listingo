<script setup lang="ts">
import { CloseOutlined } from '@ant-design/icons-vue'

defineProps<{ locked: boolean; hint?: string }>()
const emit = defineEmits<{ open: []; close: [] }>()
</script>

<template>
  <div class="workspace-batch-entry">
    <a-tooltip :title="hint">
      <button type="button" class="sample-button batch-hosting-entry" :class="{ 'batch-hosting-locked': locked }" @click="emit('open')">批量生成托管</button>
    </a-tooltip>
    <button type="button" class="workspace-batch-close" aria-label="关闭参数" @click="emit('close')"><CloseOutlined /></button>
  </div>
</template>

<style scoped>
.workspace-batch-entry { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 8px; flex-shrink: 0; padding: 12px 22px; border-bottom: 1px solid var(--line, #e8e9ef); background: #fff; }
.workspace-batch-entry .batch-hosting-entry { flex: 1; min-width: 0; margin: 0; }
.workspace-batch-close { display: none; }
@media (max-width: 760px) {
  .workspace-batch-close { display: grid; place-items: center; flex-shrink: 0; width: 32px; height: 34px; color: #6b7280; }
}
</style>
