<script lang="ts">
export type AppIconName = 'utensils' | 'car' | 'home' | 'sparkles' | 'tag' | 'plus' | 'x' | 'check' | 'chevron-down' | 'chevron-right' | 'arrow-right' | 'palette' | 'refresh' | 'calendar' | 'filter' | 'users' | 'share' | 'copy' | 'qr' | 'trash' | 'book' | 'logout' | 'edit' | 'clock' | 'alert' | 'info';

const paths: Record<AppIconName, string> = {
  utensils: 'M4 3v5a3 3 0 0 0 6 0V3M7 3v18M18 21V3c-3 2-4 5-4 9h4',
  car: 'm5 10 2-5h10l2 5M5 10h14a2 2 0 0 1 2 2v6H3v-6a2 2 0 0 1 2-2ZM5 18v2m14-2v2M7 14h1m8 0h1',
  home: 'm3 10 9-7 9 7M5 9v11h14V9m-9 11v-6h4v6',
  sparkles: 'M10 3l1.8 5.2L17 10l-5.2 1.8L10 17l-1.8-5.2L3 10l5.2-1.8L10 3Zm8 11v6m-3-3h6m-2-14v4m-2-2h4',
  tag: 'M3 4h8l9 9a2 2 0 0 1 0 2.8l-4.2 4.2a2 2 0 0 1-2.8 0L3 10V4Zm5 4h.01',
  plus: 'M12 5v14M5 12h14',
  x: 'm6 6 12 12M18 6 6 18',
  check: 'm5 12 4 4L19 6',
  'chevron-down': 'm6 9 6 6 6-6',
  'chevron-right': 'm9 6 6 6-6 6',
  'arrow-right': 'M4 12h15m-6-6 6 6-6 6',
  palette: 'M12 3a9 9 0 0 0 0 18h1a2 2 0 0 0 1.4-3.4 1.5 1.5 0 0 1 1.1-2.6H17a4 4 0 0 0 4-4c0-4.4-4-8-9-8ZM7 11h.01M10 7h.01M15 7h.01M18 11h.01',
  refresh: 'M20 4v5h-5M4 20v-5h5M20 9a8.5 8.5 0 0 0-14-3L4 8m16 8-2 2a8.5 8.5 0 0 1-14-3',
  calendar: 'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm3-2v4m8-4v4M3 10h18',
  filter: 'M3 5h18l-7 8v5l-4 2v-7L3 5Z',
  users: 'M14 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM4 20v-1a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v1M17 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v1',
  share: 'M8 12a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Zm13-7a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Zm0 14a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0ZM8 11l8-5M8 13l8 5',
  copy: 'M8 16H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v3M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2Z',
  qr: 'M3 3h6v6H3V3Zm12 0h6v6h-6V3ZM3 15h6v6H3v-6Zm12 0v3h3v3h3m0-6h-3m-3 6h.01',
  trash: 'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15m-8 4v7m4-7v7',
  book: 'M6 3h13v18H6a2 2 0 0 1 0-4h13M4 19V5a2 2 0 0 1 2-2m2 4h7m-7 4h5',
  logout: 'M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m-1-8h12m-4-4 4 4-4 4',
  edit: 'm14 5 5 5M4 20l5-1L21 7l-4-4L5 15l-1 5Z',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-5v5l3 2',
  alert: 'M10.3 4.4 2.7 18a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 4.4a2 2 0 0 0-3.4 0ZM12 9v4m0 4h.01',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-1v5m0-8h.01',
};
</script>

<script setup lang="ts">
withDefaults(defineProps<{ name: AppIconName; size?: number; label?: string }>(), {
  size: 18,
});
</script>

<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
    :role="label ? 'img' : undefined" :aria-label="label || undefined" :aria-hidden="label ? undefined : 'true'">
    <path :d="paths[name]" />
  </svg>
</template>
