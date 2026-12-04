<script setup lang="ts">
import { Background } from '@vue-flow/background'
import { Controls } from '@vue-flow/controls'
import { VueFlow, type Edge, type Node } from '@vue-flow/core'
import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'

const nodes = defineModel<Node[]>('nodes', { required: true })
const edges = defineModel<Edge[]>('edges', { required: true })
</script>

<template>
  <VueFlow v-model:nodes="nodes" v-model:edges="edges" fit-view-on-init>
    <Background pattern-color="#dad7ea" :gap="22" />
    <Controls />
  </VueFlow>
</template>
