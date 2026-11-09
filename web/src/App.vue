<script setup>
import { computed } from "vue";
import { useRoute } from "vue-router";
import AppHeader from "@/components/ui/AppHeader.vue";
import ToastHost from "@/components/ui/ToastHost.vue";

const route = useRoute();
const showHeader = computed(() => route.name && !route.meta.bare);
</script>

<template>
  <AppHeader v-if="showHeader" />
  <RouterView v-slot="{ Component, route }">
    <Transition name="page" mode="out-in">
      <component :is="Component" :key="route.path" />
    </Transition>
  </RouterView>
  <ToastHost />
</template>
