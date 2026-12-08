<script setup lang="ts">
import { computed } from 'vue';
import { memberAvatarPalette, memberInitial } from '../../ui-visuals.ts';

const props = withDefaults(defineProps<{ name: string; size?: 'xs' | 'sm' | 'md' }>(), {
  size: 'sm',
});

const palette = computed(() => memberAvatarPalette(props.name));
</script>

<template>
  <span class="member-avatar" :data-size="size" :style="{ backgroundColor: palette.bg, color: palette.fg }" aria-hidden="true">{{ memberInitial(name) }}</span>
</template>

<style scoped>
.member-avatar {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 50%;
  font-size: 14px;
  font-weight: 700;
  line-height: 1;
}
.member-avatar[data-size='xs'] { width: 24px; height: 24px; font-size: 12px; }
.member-avatar[data-size='md'] { width: 40px; height: 40px; font-size: 16px; }
</style>
