<script setup lang="ts">
import { ref } from 'vue';
import { appearances, applyAppearance, resolveAppearance, saveAppearance, type Appearance } from '../appearance.ts';
import AppIcon from './ui/AppIcon.vue';

const dialog = ref<HTMLDialogElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
function currentAppearance(): Appearance {
  return resolveAppearance(document.documentElement.dataset.interface);
}
const selected = ref<Appearance>(currentAppearance());
const notice = ref('');

function open() {
  notice.value = '';
  selected.value = currentAppearance();
  dialog.value?.showModal();
}
function close() { dialog.value?.close(); }
function restoreFocus() {
  const active = document.activeElement;
  // Async dialog 'close' must not steal focus if user/script already moved focus elsewhere.
  if (!active || active === document.body || active === document.documentElement || dialog.value?.contains(active)) {
    trigger.value?.focus({ preventScroll: true });
  }
}
function choose(value: Appearance) {
  selected.value = applyAppearance(value);
  let saved = false;
  try { saved = saveAppearance(value, window.localStorage); } catch { /* 本次仍可切换，只提示无法持久化。 */ }
  notice.value = saved ? '已保存界面选择。' : '本次已切换，当前浏览器无法保存界面选择，刷新后可能恢复默认。';
}
function backdrop(event: MouseEvent) {
  if (event.target !== dialog.value || !dialog.value) return;
  const bounds = dialog.value.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) close();
}
</script>
<template>
  <button ref="trigger" type="button" class="appearance-trigger" title="界面设置" aria-haspopup="dialog" @click="open">
    <AppIcon name="palette" :size="18" />
    <span class="sr-only">界面设置</span>
  </button>
  <dialog ref="dialog" class="appearance-dialog" aria-labelledby="appearance-title" @close="restoreFocus" @click="backdrop">
    <div class="appearance-heading"><h2 id="appearance-title">界面设置</h2><button type="button" class="appearance-close" aria-label="关闭界面设置" @click="close">×</button></div>
    <p class="appearance-intro">选一种喜欢的界面，当前账目和已填写内容会保留。</p>
    <fieldset class="appearance-options"><legend class="sr-only">选择界面</legend>
      <label v-for="theme in appearances" :key="theme.id" class="appearance-option" :class="{ selected: selected === theme.id }">
        <input type="radio" name="appearance" :value="theme.id" :checked="selected === theme.id" @change="choose(theme.id)">
        <span class="appearance-preview" :data-preview="theme.id" aria-hidden="true">
          <span class="preview-header"><i></i><i></i></span>
          <span class="preview-page"><i></i><i></i></span>
        </span>
        <span class="appearance-option-copy">{{ theme.name }}<small v-if="theme.id === 'a'">默认</small></span>
      </label>
    </fieldset>
    <p class="appearance-note">选择会保存在当前浏览器，下次打开时继续使用。</p><p v-if="notice" class="appearance-notice" role="status">{{ notice }}</p>
    <div class="appearance-actions"><button type="button" class="primary" @click="close">完成</button></div>
  </dialog>
</template>
<style scoped>
.appearance-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  width: 44px;
  height: 44px;
  padding: 0;
  border-radius: var(--radius-pill);
  border: 1px solid;
  border-color: var(--border-hairline);
  background: transparent;
  color: var(--muted);
}
.appearance-trigger:hover{background:var(--accent-soft);color:var(--accent)}
.appearance-trigger svg{flex:none}
.appearance-dialog{width:min(520px,calc(100% - 32px));max-height:calc(100dvh - 32px);overflow-y:auto;padding:28px;border:1px solid var(--line-strong);border-radius:var(--radius-modal);background:var(--surface);color:var(--ink);box-shadow:var(--shadow-modal)}
.appearance-dialog::backdrop{background:rgba(35,32,27,.25);backdrop-filter:blur(3px)}
.appearance-heading{display:flex;align-items:center;justify-content:space-between;gap:16px}
.appearance-heading h2{font-size:24px;line-height:1.4;font-weight:600;letter-spacing:-.025em}
.appearance-close{display:grid;place-items:center;width:44px;height:44px;flex:none;padding:0;border:1px solid var(--line);border-radius:50%;background:var(--surface);color:var(--muted);font-size:25px}
.appearance-close:hover{color:var(--ink);background:var(--page)}
.appearance-intro{font-size:14px;line-height:1.8;color:var(--muted);margin:12px 0 20px}
.appearance-options { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin:0; padding:0; border:0 }
.appearance-option { display:grid; grid-template-columns:minmax(0,1fr) 18px; align-items:center; gap:10px 3px; padding:10px; min-width:0; border:1px solid var(--line-strong); border-radius:12px; cursor:pointer }
.appearance-option:hover { border-color:var(--accent) }
.appearance-option.selected { border-color:var(--accent); background:var(--accent-soft) }
.appearance-option input { grid-area:2/2; width:18px; height:18px; min-height:0; margin:0; padding:0; accent-color:var(--accent) }
.appearance-preview { grid-column:1/-1; border-radius:7px; overflow:hidden; background:var(--bg-canvas); border:1px solid var(--border-hairline); pointer-events:none }
.preview-header { background:var(--masthead); display:flex; justify-content:space-between; padding:10px }
.preview-header i { width:34%; height:6px; border-radius:4px; background:var(--mast-ink) }
.preview-header i + i { width:12%; opacity:.6 }
.preview-page { display:block; background:var(--bg-surface); padding:0 9px; margin:6px; border-radius:5px }
.preview-page i { display:block; height:22px; background:radial-gradient(circle at 5px center,var(--brand-primary) 4px,transparent 5px),
  linear-gradient(var(--text-secondary),var(--text-secondary)) left 16px center / 32% 4px no-repeat,
  linear-gradient(var(--text-primary),var(--text-primary)) right center / 22% 5px no-repeat }
.preview-page i + i { border-top:1px solid var(--border-hairline) }
.appearance-option-copy { display:flex; flex-wrap:wrap; align-items:center; gap:5px; font-weight:600; font-size:15px }
.appearance-option-copy small { color:var(--muted); font-size:12px; font-weight:400 }
.appearance-note{color:var(--muted);font-size:12px;line-height:1.8;margin-top:16px}.appearance-notice{font-size:13px;line-height:1.8;color:var(--ink);background:var(--accent-soft);padding:11px 13px;border-radius:var(--radius-control);margin-top:14px;overflow-wrap:anywhere}
.appearance-actions{display:flex;justify-content:flex-end;margin-top:20px;padding-top:16px;border-top:1px solid var(--line)}.appearance-actions .primary{min-width:104px;min-height:44px}
@media(max-width:500px){
  .appearance-dialog{padding:18px 14px}
  .appearance-options{gap:8px}
  .appearance-option{padding:7px}
  .appearance-option-copy{font-size:14px}
  .appearance-heading h2{font-size:21px}
}
@media(max-width:374px){.appearance-option-copy small{display:none}}
</style>
