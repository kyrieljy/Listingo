<script setup lang="ts">
import { ExclamationCircleOutlined } from '@ant-design/icons-vue'
</script>

<template>
  <a-tooltip title="同一商品的不同角度，第一张为主图。" :trigger="['hover', 'focus']">
    <button type="button" class="source-product-info" aria-label="商品原图说明"><ExclamationCircleOutlined /></button>
  </a-tooltip>
</template>

<style scoped>
.source-product-info { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 auto; width: 20px; height: 20px; padding: 0; margin-left: 4px; border: 0; border-radius: 50%; background: transparent; color: #8b93a2; font-size: 14px; cursor: help; }
.source-product-info:hover, .source-product-info:focus-visible { color: var(--purple, #6c5ce7); }
.source-product-info:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
:global(.section-title) > .source-product-info { margin-left: 0; color: #8b93a2; font-size: 14px; }
</style>
