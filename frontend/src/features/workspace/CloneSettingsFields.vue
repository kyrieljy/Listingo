<script setup lang="ts">
import { cloneLanguages, cloneRatios, maxCloneRequirementsLength } from './clone-model'
defineProps<{ values: Record<string, unknown>; follow?: boolean }>()
const emit = defineEmits<{ change: [string,string] }>()
const change = (key:string,event:Event) => emit('change',key,(event.target as HTMLInputElement).value)
</script>
<template><div class="batch-global-grid clone-settings-grid">
  <label>复刻程度<select :value="values.clone_mode ?? ''" @change="change('clone_mode',$event)"><option v-if="follow" value="">跟随全局</option><option value="faithful">高度复刻</option><option value="style">参考风格</option></select></label>
  <label>图片语言<select :value="values.output_language ?? ''" @change="change('output_language',$event)"><option v-if="follow" value="">跟随全局</option><option v-for="v in cloneLanguages" :key="v" :value="v">{{ v }}</option></select></label>
  <label v-if="values.output_language==='自定义'">自定义语言<input :value="values.custom_language ?? ''" maxlength="80" placeholder="填写目标语言" @input="change('custom_language',$event)" /></label>
  <label>图片比例<select :value="values.aspect_ratio ?? ''" @change="change('aspect_ratio',$event)"><option v-if="follow" value="">跟随全局</option><option v-for="v in cloneRatios" :key="v" :value="v">{{ v==='reference' ? '参考图比例' : v }}</option></select></label>
  <label>生成偏好<select :value="values.model_preference ?? ''" @change="change('model_preference',$event)"><option v-if="follow" value="">跟随全局</option><option value="speed">生成速度优先</option><option value="quality">生成质量优先</option></select></label>
  <label class="clone-wide">统一复刻要求（选填）<textarea :value="values.extra_requirements ?? ''" :maxlength="maxCloneRequirementsLength" :placeholder="follow ? '默认跟随全局要求' : '例如：调整背景或填写商品卖点'" @input="change('extra_requirements',$event)" /></label>
</div></template>
<style scoped>
.clone-wide { grid-column: 1 / -1; }
.clone-settings-grid input:not([type="checkbox"]), .clone-wide textarea { box-sizing: border-box; width: 100%; margin-top: 7px; border: 1px solid #e1e4eb; border-radius: 8px; background: #f7f8fb; color: #20242c; font-size: 14px; }
.clone-settings-grid input:not([type="checkbox"]) { height: 40px; padding: 0 12px; }
.clone-wide textarea { display: block; min-height: 88px; padding: 10px 12px; resize: vertical; line-height: 1.65; }
.clone-wide textarea::placeholder { color: #8b93a2; font-weight: 400; }
</style>
