<script setup lang="ts">
import type { ExpenseCategory } from '../../../../../packages/contracts/src/index.ts';
import AppIcon, { type AppIconName } from './AppIcon.vue';

withDefaults(defineProps<{ category: ExpenseCategory; size?: 'sm' | 'md' }>(), {
  size: 'md',
});

const icons: Record<ExpenseCategory, AppIconName> = {
  FOOD: 'utensils',
  TRANSPORT: 'car',
  HOUSING: 'home',
  OTHER: 'sparkles',
};
</script>

<template>
  <span class="category-badge" :data-kind="category" :data-size="size" aria-hidden="true">
    <AppIcon :name="icons[category]" :size="size === 'sm' ? 15 : 18" />
  </span>
</template>

<style scoped>
.category-badge {
  display: inline-grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: 50%;
}
.category-badge[data-size='sm'] { width: 32px; height: 32px; }
.category-badge[data-kind='FOOD'] { background: var(--cat-food-bg); color: var(--cat-food-fg); }
.category-badge[data-kind='TRANSPORT'] { background: var(--cat-transport-bg); color: var(--cat-transport-fg); }
.category-badge[data-kind='HOUSING'] { background: var(--cat-housing-bg); color: var(--cat-housing-fg); }
.category-badge[data-kind='OTHER'] { background: var(--cat-other-bg); color: var(--cat-other-fg); }
</style>
