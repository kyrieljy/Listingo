<script setup lang="ts">
import { RocketOutlined } from '@ant-design/icons-vue'

defineProps<{ count: number; busy?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ generate: [] }>()
</script>

<template>
  <button type="button" class="generate-button workspace-generate-button" :disabled="disabled || busy" :aria-busy="busy || undefined" @click="emit('generate')">
    <RocketOutlined />{{ busy ? '生成中…' : `生成图片 ${count} 张` }}
  </button>
</template>

<style scoped>
.workspace-generate-button { font-size: 14px; line-height: 1.25; }
</style>
