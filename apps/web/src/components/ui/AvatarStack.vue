<script setup lang="ts">
import { computed } from 'vue';
import MemberAvatar from './MemberAvatar.vue';

const props = withDefaults(defineProps<{
  names: readonly string[];
  max?: number;
  size?: 'xs' | 'sm';
}>(), { max: 4, size: 'xs' });

const visibleNames = computed(() => props.names.slice(0, Math.max(0, props.max)));
const remaining = computed(() => props.names.length - visibleNames.value.length);
</script>

<template>
  <span class="avatar-stack" :data-size="size" aria-hidden="true">
    <MemberAvatar v-for="(name, index) in visibleNames" :key="index" :name="name" :size="size" />
    <span v-if="remaining" class="avatar-stack__remaining">+{{ remaining }}</span>
  </span>
</template>

<style scoped>
.avatar-stack {
  --avatar-stack-size: 24px;
  display: inline-flex;
  align-items: center;
}
.avatar-stack[data-size='sm'] { --avatar-stack-size: 32px; }
.avatar-stack > * {
  box-sizing: border-box;
  border: 2px solid var(--bg-surface);
}
.avatar-stack > * + * { margin-inline-start: -6px; }
.avatar-stack__remaining {
  display: inline-grid;
  place-items: center;
  min-width: var(--avatar-stack-size);
  height: var(--avatar-stack-size);
  padding-inline: 2px;
  border-radius: 999px;
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}
</style>
