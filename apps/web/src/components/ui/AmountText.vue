<script setup lang="ts">
import { computed } from 'vue';
import { moneyParts } from '../../finance.ts';

const props = withDefaults(defineProps<{
  fen: string;
  size?: 'sm' | 'md' | 'lg' | 'xl';
  showSign?: boolean;
  tone?: 'default' | 'receivable' | 'payable' | 'inherit';
}>(), {
  size: 'md',
  showSign: false,
  tone: 'default',
});

const amount = computed(() => BigInt(props.fen));
const parts = computed(() => moneyParts((amount.value < 0n ? -amount.value : amount.value).toString()));
const sign = computed(() => {
  if (amount.value < 0n) return '-';
  return props.showSign && amount.value > 0n ? '+' : '';
});
</script>

<template>
  <span class="amount" :data-size="size" :data-tone="tone">{{ sign }}<span class="currency">¥</span><span class="integer">{{ parts.integer }}</span><span class="fraction">{{ parts.fraction }}</span></span>
</template>

<style scoped>
.amount {
  color: var(--text-primary, inherit);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  font-size: 16px;
}
.amount[data-size='sm'] { font-size: 14px; }
.amount[data-size='lg'] { font-size: 20px; }
.amount[data-size='xl'] { font-size: 28px; }
.amount[data-tone='receivable'] { color: var(--status-receivable-fg); }
.amount[data-tone='payable'] { color: var(--status-payable-fg); }
.amount[data-tone='inherit'] { color: inherit; }
.currency { font-size: 0.78em; }
.integer { font-weight: 700; }
.fraction { font-size: calc(1em - 2px); opacity: 0.55; }
.amount[data-tone='receivable'] .fraction,
.amount[data-tone='payable'] .fraction { opacity: 1; font-weight: 500; }
</style>
