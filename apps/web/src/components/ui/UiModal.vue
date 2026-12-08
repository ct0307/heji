<script lang="ts">
import { nextTick, useId, useTemplateRef, watch, type Ref } from 'vue';

interface DialogLayer {
  panel: Readonly<Ref<HTMLElement | null>>;
}

const dialogLayers: DialogLayer[] = [];
const overflowProperties = ['overflow-x', 'overflow-y'] as const;
let originalOverflow: { property: string; value: string; priority: string }[] = [];
let originalFocus: Element | null = null;
const focusableSelector = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function focusableChildren(panel: HTMLElement) {
  return [...panel.querySelectorAll<HTMLElement>(focusableSelector)].filter((element) =>
    element.tabIndex >= 0 && !element.matches(':disabled, input[type="hidden"]') &&
    element.getClientRects().length > 0 && getComputedStyle(element).visibility === 'visible',
  );
}

export function useDialogLayer(
  props: { open: boolean; locked: boolean },
  emitClose: () => void,
) {
  const titleId = useId();
  const panel = useTemplateRef<HTMLElement>('panel');

  function requestClose() {
    if (props.open && !props.locked) emitClose();
  }

  watch(() => props.open, (open, _, onCleanup) => {
    if (!open || typeof document === 'undefined') return;

    const bodyStyle = document.body.style;
    if (dialogLayers.length === 0) {
      originalFocus = document.activeElement;
      originalOverflow = overflowProperties.map((property) => ({
        property,
        value: bodyStyle.getPropertyValue(property),
        priority: bodyStyle.getPropertyPriority(property),
      }));
      for (const property of overflowProperties) bodyStyle.setProperty(property, 'hidden');
    }
    const layer: DialogLayer = { panel };
    dialogLayers.push(layer);

    function handleKeydown(event: KeyboardEvent) {
      if (event.defaultPrevented || dialogLayers.at(-1) !== layer) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        if (!event.repeat) requestClose();
        return;
      }
      const currentPanel = layer.panel.value;
      if (event.key !== 'Tab' || !currentPanel) return;

      const focusable = focusableChildren(currentPanel);
      const active = document.activeElement;
      const first = focusable[0];
      const last = focusable.at(-1);
      const boundary = event.shiftKey ? first : last;
      if (!first || active === currentPanel || !currentPanel.contains(active) || active === boundary) {
        event.preventDefault();
        const target = event.shiftKey ? last : first;
        (target ?? currentPanel).focus({ preventScroll: true });
      }
    }

    function handleFocusin(event: FocusEvent) {
      const currentPanel = layer.panel.value;
      if (dialogLayers.at(-1) !== layer || !currentPanel || currentPanel.contains(event.target as Node)) return;
      const target = focusableChildren(currentPanel)[0] ?? currentPanel;
      target.focus({ preventScroll: true });
    }

    document.addEventListener('keydown', handleKeydown);
    document.addEventListener('focusin', handleFocusin, true);
    void nextTick(() => {
      if (dialogLayers.at(-1) === layer) panel.value?.focus({ preventScroll: true });
    });

    onCleanup(() => {
      document.removeEventListener('keydown', handleKeydown);
      document.removeEventListener('focusin', handleFocusin, true);
      dialogLayers.splice(dialogLayers.indexOf(layer), 1);
      if (dialogLayers.length > 0) {
        dialogLayers.at(-1)?.panel.value?.focus({ preventScroll: true });
        return;
      }
      for (const { property, value, priority } of originalOverflow) {
        if (value) bodyStyle.setProperty(property, value, priority);
        else bodyStyle.removeProperty(property);
      }
      originalOverflow = [];
      const trigger = originalFocus;
      originalFocus = null;
      if (trigger instanceof HTMLElement && trigger.isConnected) {
        trigger.focus({ preventScroll: true });
      }
    });
  }, { immediate: true });

  return { titleId, requestClose };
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
const { titleId, requestClose } = useDialogLayer(props, () => emit('requestClose'));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="ui-dialog-backdrop ui-modal"
      :class="{ 'ui-modal--sheet': mobileSheet }"
      @click.self="closeOnBackdrop && requestClose()"
    >
      <section
        ref="panel"
        class="ui-dialog-panel ui-modal__panel"
        :style="{ '--modal-width': maxWidth }"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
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
    </div>
  </Teleport>
</template>

<style>
.ui-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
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
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.ui-modal__panel {
  width: min(var(--modal-width), 100%);
  max-height: 88dvh;
  border-radius: var(--radius-modal);
  animation: ui-modal-enter 160ms ease-out;
}
@keyframes ui-modal-enter {
  from { opacity: 0; transform: translateY(8px); }
}
@media (max-width: 639px) {
  .ui-modal--sheet { align-items: flex-end; padding: 0; }
  .ui-modal--sheet .ui-modal__panel {
    width: 100%;
    padding-bottom: env(safe-area-inset-bottom);
    border-radius: 24px 24px 0 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .ui-modal__panel { animation: none; }
}
</style>
