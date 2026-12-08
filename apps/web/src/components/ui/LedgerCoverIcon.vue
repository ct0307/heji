<script setup lang="ts">
import { computed } from 'vue';
import { resolveLedgerCover } from '../../ui-visuals.ts';

const props = withDefaults(defineProps<{
  bookId: string;
  name: string;
  size?: 'sm' | 'md' | 'lg';
  customEmoji?: string;
}>(), { size: 'md' });

function readStorage(): Storage | undefined {
  try {
    return typeof window === 'undefined' ? undefined : window.localStorage;
  } catch {
    return undefined;
  }
}

const emoji = computed(() =>
  props.customEmoji?.trim() || resolveLedgerCover(props.bookId, props.name, readStorage()),
);
</script>

<template>
  <span class="ledger-cover-icon" :data-size="size" aria-hidden="true">{{ emoji }}</span>
</template>

<style scoped>
.ledger-cover-icon {
  box-sizing: border-box;
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 44px;
  height: 44px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  font-size: 22px;
  line-height: 1;
}
.ledger-cover-icon[data-size='sm'] { width: 36px; height: 36px; font-size: 18px; }
.ledger-cover-icon[data-size='lg'] { width: 52px; height: 52px; font-size: 26px; }
</style>
