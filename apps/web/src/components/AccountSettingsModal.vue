<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import UiModal from './ui/UiModal.vue';
import { changePassword, session, updateDisplayName } from '../api.ts';
import { showToast } from '../toast.ts';

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

const isDemoUser = computed(() => Boolean(session.user?.email.toLowerCase().endsWith('@demo.heji.invalid')));
const displayName = ref('');
const nameBusy = ref(false);
const nameError = ref('');

const currentPassword = ref('');
const newPassword = ref('');
const confirmPassword = ref('');
const passBusy = ref(false);
const passError = ref('');
const anyBusy = computed(() => nameBusy.value || passBusy.value);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    displayName.value = session.user?.displayName ?? '';
    nameError.value = '';
    passError.value = '';
    currentPassword.value = '';
    newPassword.value = '';
    confirmPassword.value = '';
  },
);

function handleClose() {
  if (anyBusy.value) return;
  currentPassword.value = '';
  newPassword.value = '';
  confirmPassword.value = '';
  passError.value = '';
  emit('close');
}

async function saveDisplayName() {
  if (anyBusy.value) return;
  const trimmed = displayName.value.trim();
  if (!trimmed || trimmed.length > 40) {
    nameError.value = '昵称不能为空且不能超过 40 个字符';
    return;
  }
  nameBusy.value = true;
  nameError.value = '';
  try {
    await updateDisplayName(trimmed);
    displayName.value = trimmed;
    showToast('昵称已更新');
  } catch (cause) {
    nameError.value = cause instanceof Error ? cause.message : '暂时无法修改昵称';
  } finally {
    nameBusy.value = false;
  }
}

async function savePassword() {
  if (anyBusy.value || isDemoUser.value) return;
  if (!currentPassword.value) {
    passError.value = '请输入原密码';
    return;
  }
  if (newPassword.value.length < 10 || newPassword.value.length > 128) {
    passError.value = '新密码须为 10 至 128 个字符';
    return;
  }
  if (newPassword.value !== confirmPassword.value) {
    passError.value = '两次输入的新密码不一致';
    return;
  }
  passBusy.value = true;
  passError.value = '';
  try {
    await changePassword(currentPassword.value, newPassword.value);
    currentPassword.value = '';
    newPassword.value = '';
    confirmPassword.value = '';
    showToast('密码已更新，其他端会话已失效');
    emit('close');
  } catch (cause) {
    passError.value = cause instanceof Error ? cause.message : '暂时无法修改密码';
  } finally {
    passBusy.value = false;
  }
}
</script>

<template>
  <UiModal
    :open="open"
    title="账号设置"
    max-width="460px"
    :mobile-sheet="true"
    :locked="anyBusy"
    @request-close="handleClose"
  >
    <div class="account-settings-sections">
      <form class="account-settings-form" @submit.prevent="saveDisplayName">
        <h3>个人昵称</h3>
        <label>
          <span>显示昵称（1–40 字）</span>
          <input
            v-model="displayName"
            type="text"
            maxlength="40"
            autocomplete="nickname"
            :disabled="anyBusy"
            required
          >
        </label>
        <p v-if="nameError" class="error" role="alert">{{ nameError }}</p>
        <button type="submit" class="primary account-settings-btn" :disabled="anyBusy">
          {{ nameBusy ? '正在保存…' : '保存昵称' }}
        </button>
      </form>

      <div class="account-settings-divider" aria-hidden="true"></div>

      <section v-if="isDemoUser" class="account-settings-form">
        <h3>登录密码</h3>
        <p class="notice" role="status">体验账号不支持修改密码，注册正式账号后可使用。</p>
      </section>

      <form v-else class="account-settings-form" @submit.prevent="savePassword">
        <h3>修改密码</h3>
        <p class="muted small">修改密码会吊销其他设备的全部登录会话，并更新当前安全凭证。</p>
        <label>
          <span>原密码</span>
          <input
            v-model="currentPassword"
            type="password"
            autocomplete="current-password"
            maxlength="128"
            :disabled="anyBusy"
            required
          >
        </label>
        <label>
          <span>新密码（至少 10 个字符）</span>
          <input
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            minlength="10"
            maxlength="128"
            :disabled="anyBusy"
            required
          >
        </label>
        <label>
          <span>确认新密码</span>
          <input
            v-model="confirmPassword"
            type="password"
            autocomplete="new-password"
            minlength="10"
            maxlength="128"
            :disabled="anyBusy"
            required
          >
        </label>
        <p v-if="passError" class="error" role="alert">{{ passError }}</p>
        <button type="submit" class="secondary account-settings-btn" :disabled="anyBusy">
          {{ passBusy ? '正在更新…' : '更新密码' }}
        </button>
      </form>
    </div>
  </UiModal>
</template>

<style scoped>
.account-settings-sections { display: grid; gap: 18px; }
.account-settings-form { display: grid; gap: 10px; }
.account-settings-form h3 { margin: 0; font-size: 16px; }
.account-settings-form label { display: grid; gap: 6px; font-size: 14px; }
.account-settings-form input { min-height: 44px; font-size: 16px; }
.account-settings-btn { min-height: 44px; }
.account-settings-divider { border-top: 1px solid var(--border-hairline); }
</style>
