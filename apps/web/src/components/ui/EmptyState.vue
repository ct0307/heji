<script setup lang="ts">
import AppIcon, { type AppIconName } from './AppIcon.vue';

withDefaults(defineProps<{
  icon?: AppIconName;
  emoji?: string;
  title: string;
  description?: string;
  compact?: boolean;
}>(), { compact: false });
</script>

<template>
  <div class="empty-state" :class="{ 'empty-state--compact': compact }">
    <span v-if="emoji || icon" class="empty-state__icon" aria-hidden="true">
      <template v-if="emoji">{{ emoji }}</template>
      <AppIcon v-else-if="icon" :name="icon" :size="compact ? 20 : 24" />
    </span>
    <h3>{{ title }}</h3>
    <p v-if="description">{{ description }}</p>
    <div v-if="$slots.action" class="empty-state__action"><slot name="action" /></div>
  </div>
</template>

<style scoped>
.empty-state {
  display: grid;
  justify-items: center;
  gap: 8px;
  padding: 36px 16px;
  color: var(--text-primary);
  text-align: center;
}
.empty-state--compact { padding-block: 18px; }
.empty-state__icon {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  margin-bottom: 4px;
  border-radius: 50%;
  background: color-mix(in srgb, #f9e8d6 65%, var(--bg-surface));
  color: #805637;
  font-size: 24px;
}
.empty-state--compact .empty-state__icon { width: 40px; height: 40px; font-size: 20px; }
.empty-state h3 { margin: 0; font-size: 1rem; }
.empty-state p { max-width: 32ch; margin: 0; color: var(--text-secondary); }
.empty-state__action { margin-top: 4px; }
</style>
