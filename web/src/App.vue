<script setup>
import { computed } from "vue";
import { useRoute } from "vue-router";
import AppHeader from "./components/AppHeader.vue";
import ToastHost from "./components/ToastHost.vue";

const route = useRoute();
const showHeader = computed(() => route.name && !route.meta.bare);
</script>

<template>
  <AppHeader v-if="showHeader" />
  <RouterView />
  <ToastHost />
</template>
