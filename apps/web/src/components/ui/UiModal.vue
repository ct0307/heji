<script lang="ts">
import { nextTick, useId, useTemplateRef, watch, type Ref } from 'vue';

interface DialogLayer {
  panel: Readonly<Ref<HTMLElement | null>>;
  dialogEl: Readonly<Ref<HTMLDialogElement | null>>;
  previousFocus: Element | null;
  ownerLayer: DialogLayer | null;
  pendingResyncCloses: number;
}

const dialogLayers: DialogLayer[] = [];
const overflowProperties = ['overflow-x', 'overflow-y'] as const;
let lockedCount = 0;
let originalOverflow: { property: string; value: string; priority: string }[] = [];

function resyncTopLayersFrom(startIndex: number) {
  if (startIndex < 0 || startIndex >= dialogLayers.length) return;
  const currentTop = dialogLayers.at(-1)?.dialogEl.value;
  const focusedBefore = currentTop?.contains(document.activeElement) ? document.activeElement : null;
  for (let i = dialogLayers.length - 1; i > startIndex; i--) {
    const upperLayer = dialogLayers[i]!;
    const dialog = upperLayer.dialogEl.value;
    if (dialog?.open) {
      upperLayer.pendingResyncCloses++;
      dialog.close();
    }
  }
  for (let i = startIndex; i < dialogLayers.length; i++) {
    const dialog = dialogLayers[i]!.dialogEl.value;
    if (dialog && !dialog.open) dialog.showModal();
  }
  const newTop = dialogLayers.at(-1)?.dialogEl.value;
  if (focusedBefore instanceof HTMLElement && focusedBefore.isConnected &&
    !focusedBefore.hasAttribute('disabled') && newTop?.contains(focusedBefore)) {
    focusedBefore.focus({ preventScroll: true });
  }
}

export function useDialogLayer(
  props: { open: boolean; locked: boolean },
  emitClose: () => void,
) {
  const titleId = useId();
  const panel = useTemplateRef<HTMLElement>('panel');
  const dialogEl = useTemplateRef<HTMLDialogElement>('dialogEl');

  function requestClose() {
    if (props.open && !props.locked) emitClose();
  }

  watch(() => props.open, (open, _, onCleanup) => {
    if (!open || typeof document === 'undefined') return;

    const bodyStyle = document.body.style;
    if (lockedCount === 0) {
      originalOverflow = overflowProperties.map((property) => ({
        property,
        value: bodyStyle.getPropertyValue(property),
        priority: bodyStyle.getPropertyPriority(property),
      }));
      for (const property of overflowProperties) bodyStyle.setProperty(property, 'hidden');
    }
    lockedCount++;

    const layer: DialogLayer = { panel, dialogEl, previousFocus: null, ownerLayer: null, pendingResyncCloses: 0 };
    let active = true;
    let released = false;

    function releaseLayer() {
      if (released) return;
      released = true;
      active = false;
      const index = dialogLayers.indexOf(layer);
      const wasTop = index !== -1 && index === dialogLayers.length - 1;
      if (index !== -1) {
        const closingDialog = dialogEl.value;
        for (let i = index + 1; i < dialogLayers.length; i++) {
          const upper = dialogLayers[i]!;
          if (upper.ownerLayer === layer || (upper.previousFocus && closingDialog?.contains(upper.previousFocus))) {
            upper.previousFocus = layer.previousFocus;
            upper.ownerLayer = layer.ownerLayer;
          }
        }
        dialogLayers.splice(index, 1);
      }
      if (dialogEl.value?.open) dialogEl.value.close();
      lockedCount = Math.max(0, lockedCount - 1);
      if (lockedCount === 0) {
        for (const { property, value, priority } of originalOverflow) {
          if (value) bodyStyle.setProperty(property, value, priority);
          else bodyStyle.removeProperty(property);
        }
        originalOverflow = [];
      }
      if (wasTop) {
        const topLayer = dialogLayers.at(-1);
        const trigger = layer.previousFocus;
        if (trigger instanceof HTMLElement && trigger.isConnected &&
          (!topLayer || topLayer.dialogEl.value?.contains(trigger))) {
          trigger.focus({ preventScroll: true });
        } else {
          topLayer?.panel.value?.focus({ preventScroll: true });
        }
      }
    }

    function handleDialogSubmit(event: SubmitEvent) {
      const form = event.target instanceof HTMLFormElement ? event.target : null;
      const method = (event.submitter?.getAttribute('formmethod') ?? form?.getAttribute('method') ?? '').toLowerCase();
      if (method !== 'dialog') return;
      event.preventDefault();
      requestClose();
    }

    function handleNativeClose() {
      if (layer.pendingResyncCloses > 0) {
        layer.pendingResyncCloses--;
        return;
      }
      if (released || !active || dialogEl.value?.open) return;
      const index = dialogLayers.indexOf(layer);
      if (props.locked) {
        if (props.open && index !== -1) resyncTopLayersFrom(index);
        return;
      }
      if (props.open) {
        emitClose();
        void nextTick(() => {
          if (!active || released || !props.open) return;
          const currentIndex = dialogLayers.indexOf(layer);
          if (currentIndex !== -1 && dialogEl.value && !dialogEl.value.open) {
            resyncTopLayersFrom(currentIndex);
          }
        });
      }
    }

    let boundDialog: HTMLDialogElement | null = null;
    void nextTick(() => {
      if (!active || !dialogEl.value || dialogEl.value.open) return;
      const activeEl = document.activeElement;
      layer.previousFocus = activeEl;
      let owner: DialogLayer | null = null;
      for (let i = dialogLayers.length - 1; i >= 0; i--) {
        if (activeEl && dialogLayers[i]!.dialogEl.value?.contains(activeEl)) {
          owner = dialogLayers[i]!;
          break;
        }
      }
      layer.ownerLayer = owner;
      boundDialog = dialogEl.value;
      boundDialog.addEventListener('submit', handleDialogSubmit);
      boundDialog.addEventListener('close', handleNativeClose);
      dialogLayers.push(layer);
      boundDialog.showModal();
    });

    onCleanup(() => {
      boundDialog?.removeEventListener('submit', handleDialogSubmit);
      boundDialog?.removeEventListener('close', handleNativeClose);
      boundDialog = null;
      releaseLayer();
    });
  }, { immediate: true });

  return { titleId, dialogEl, requestClose };
}
</script>

<script setup lang="ts">
import AppIcon from './AppIcon.vue';

const props = withDefaults(defineProps<{
  open: boolean;
  title: string;
  maxWidth?: string;
  closeLabel?: string;
  mobileSheet?: boolean;
  closeOnBackdrop?: boolean;
  locked?: boolean;
}>(), {
  maxWidth: '460px',
  closeLabel: '关闭弹窗',
  mobileSheet: false,
  closeOnBackdrop: true,
  locked: false,
});
const emit = defineEmits<{ requestClose: [] }>();
const { titleId, dialogEl, requestClose } = useDialogLayer(props, () => emit('requestClose'));
function handleBackdropClick(event: MouseEvent) {
  const dialog = dialogEl.value;
  if (event.target !== dialog || !dialog) return;
  const bounds = dialog.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right ||
    event.clientY < bounds.top || event.clientY > bounds.bottom) {
    if (props.closeOnBackdrop) requestClose();
  }
}
</script>

<template>
  <Teleport to="body">
    <dialog
      v-if="open"
      ref="dialogEl"
      class="ui-dialog-backdrop ui-modal"
      :class="{ 'ui-modal--sheet': mobileSheet }"
      :style="{ '--modal-width': maxWidth }"
      :aria-labelledby="titleId"
      @cancel.prevent="requestClose"
      @click="handleBackdropClick"
    >
      <section
        ref="panel"
        class="ui-dialog-panel ui-modal__panel"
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

<style>
.ui-dialog-backdrop {
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  overflow: visible;
}
.ui-dialog-backdrop::backdrop {
  background: rgba(35, 32, 27, 0.25);
  backdrop-filter: blur(3px);
}
.ui-dialog-panel {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-modal);
}
.ui-dialog-header {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  padding: 12px 16px 12px 20px;
  border-bottom: 1px solid var(--border-hairline);
}
.ui-dialog-header h2 {
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
  font-size: 1.125rem;
}
.ui-dialog-close {
  display: grid;
  flex: none;
  place-items: center;
  min-width: 44px;
  min-height: 44px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-control);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.ui-dialog-close:hover:enabled { background: var(--bg-subtle); }
.ui-dialog-close:disabled { opacity: 0.5; cursor: default; }
.ui-dialog-content {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 16px 20px;
}
.ui-dialog-footer {
  flex: none;
  padding: 12px 20px;
  border-top: 1px solid var(--border-hairline);
}
</style>

<style scoped>
.ui-modal {
  box-sizing: border-box;
  width: min(var(--modal-width, 460px), calc(100% - 32px));
  max-width: calc(100% - 32px);
  max-height: min(88dvh, calc(var(--vvh, 100dvh) - 16px));
  margin: auto;
  border-radius: var(--radius-modal);
  overflow: hidden;
}
.ui-modal__panel {
  width: 100%;
  max-height: min(88dvh, calc(var(--vvh, 100dvh) - 16px));
  border-radius: var(--radius-modal);
  animation: ui-modal-enter 160ms ease-out;
}
@keyframes ui-modal-enter {
  from { opacity: 0; transform: translateY(8px); }
}
@media (max-width: 639px) {
  .ui-modal--sheet {
    width: 100%;
    max-width: 100%;
    max-height: min(92dvh, calc(var(--vvh, 100dvh) - 12px));
    margin: auto 0 var(--kb-inset, 0px);
    border-radius: 24px 24px 0 0;
  }
  .ui-modal--sheet .ui-modal__panel {
    max-height: min(92dvh, calc(var(--vvh, 100dvh) - 12px));
    padding-bottom: env(safe-area-inset-bottom);
    border-radius: 24px 24px 0 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .ui-modal__panel { animation: none; }
}
</style>

<style>
@media (max-width: 700px) {
  html[data-keyboard-open='true'] .ui-modal {
    max-height: calc(var(--vvh, 100dvh) - 16px);
    margin: auto auto var(--kb-inset, 0px);
  }
}
</style>
