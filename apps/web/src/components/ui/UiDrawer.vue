<script setup lang="ts">
import AppIcon from './AppIcon.vue';
import { useDialogLayer } from './UiModal.vue';

const props = withDefaults(defineProps<{
  open: boolean;
  title: string;
  width?: string;
  closeLabel?: string;
  locked?: boolean;
}>(), { width: '420px', closeLabel: '关闭抽屉', locked: false });
const emit = defineEmits<{ requestClose: [] }>();
const { titleId, requestClose } = useDialogLayer(props, () => emit('requestClose'));
</script>

<template>
  <Teleport to="body">
    <dialog v-if="open" ref="dialogEl" class="ui-dialog-backdrop ui-drawer" :aria-labelledby="titleId" @cancel.prevent="requestClose" @click.self="requestClose">
      <section
        ref="panel"
        class="ui-dialog-panel ui-drawer__panel"
        :style="{ '--drawer-width': width }"
        tabindex="-1"
      >
        <header class="ui-dialog-header">
          <h2 :id="titleId">{{ title }}</h2>
          <slot name="header-extra" />
          <button class="ui-dialog-close" type="button" :aria-label="closeLabel" :disabled="locked" @click="requestClose">
            <AppIcon name="x" :size="18" />
          </button>
        </header>
        <div class="ui-dialog-content"><slot /></div>
        <footer v-if="$slots.footer" class="ui-dialog-footer"><slot name="footer" /></footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.ui-drawer {
  width: 100vw;
  max-width: none;
  height: 100dvh;
  max-height: none;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  overflow: visible;
}
.ui-drawer[open] {
  display: flex;
  justify-content: flex-end;
}
.ui-drawer__panel {
  width: min(var(--drawer-width), 100vw);
  height: 100dvh;
  border-radius: 24px 0 0 24px;
  animation: ui-drawer-enter 200ms ease-out;
}
@keyframes ui-drawer-enter {
  from { transform: translateX(100%); }
}
@media (max-width: 639px) {
  .ui-drawer__panel {
    width: 100%;
    padding-bottom: env(safe-area-inset-bottom);
    border-radius: 0;
  }
  @keyframes ui-drawer-enter {
    from { transform: translateY(100%); }
  }
}
@media (prefers-reduced-motion: reduce) {
  .ui-drawer__panel { animation: none; }
}
</style>
