<script setup lang="ts">
import { computed } from 'vue';
import { buildInvitationQr } from '../invitation-qr.ts';

const props = defineProps<{ link: string; origin?: string }>();
const qr = computed(() => buildInvitationQr(
  props.link, props.origin ?? (typeof location !== 'undefined' ? location.origin : ''),
));
</script>

<template>
  <div class="invitation-qr-card">
    <svg v-if="qr" class="invitation-qr-svg" :viewBox="`0 0 ${qr.size} ${qr.size}`" role="img"
      aria-label="邀请加入账本二维码" shape-rendering="crispEdges">
      <rect width="100%" height="100%" fill="#ffffff" />
      <path :d="qr.path" fill="#111111" />
    </svg>
    <p v-else class="notice" role="status">无法生成二维码，请使用上方的「复制邀请链接」。</p>
    <p class="muted small">二维码编码内容与上方邀请链接完全一致，供一次性加入（24小时内有效）。</p>
    <p v-if="qr?.isLoopback" class="notice">当前地址为本机回环地址，此二维码仅本机可用；跨设备扫码请使用可达的局域网地址或部署域名。</p>
    <p v-else-if="qr" class="muted small">当面扫码即可打开同一邀请确认页。</p>
  </div>
</template>
