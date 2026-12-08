<template>
  <v-app>
    <v-main class="pa-4">
      <Page v-if="activeView === 'page'" @switch="activeView = 'config'" />
      <Config v-else @switch="activeView = 'page'" />
    </v-main>
  </v-app>
</template>

<script setup>
import { ref } from 'vue'
import Page from './components/Page.vue'
import Config from './components/Config.vue'

const activeView = ref('page')
</script>
