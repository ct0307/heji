<script setup lang="ts">
import { ref } from 'vue';
import { saveAppearance, type Appearance } from '../appearance.ts';

const dialog = ref<HTMLDialogElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
function currentAppearance(): Appearance {
  const value = document.documentElement.dataset.interface;
  return value === 'b' || value === 'c' ? value : 'a';
}
const selected = ref<Appearance>(currentAppearance());
const notice = ref('');

function open() {
  notice.value = '';
  selected.value = currentAppearance();
  dialog.value?.showModal();
}
function close() { dialog.value?.close(); }
function restoreFocus() { trigger.value?.focus({ preventScroll: true }); }
function choose(value: Appearance) {
  selected.value = value;
  document.documentElement.dataset.interface = value;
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
  <button ref="trigger" type="button" class="appearance-trigger" aria-haspopup="dialog" @click="open">
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 3v18M12 7h.01M12 12h.01M12 17h.01"/></svg>
    <span>界面设置</span>
  </button>
  <dialog ref="dialog" class="appearance-dialog" aria-labelledby="appearance-title" @close="restoreFocus" @click="backdrop">
    <div class="appearance-heading"><h2 id="appearance-title">界面设置</h2><button type="button" class="appearance-close" aria-label="关闭界面设置" @click="close">×</button></div>
    <p class="appearance-intro">选一种喜欢的界面，当前账目和已填写内容会保留。</p>
    <fieldset class="appearance-options"><legend class="sr-only">选择界面</legend>
      <label class="appearance-option" :class="{ selected: selected === 'a' }">
        <input type="radio" name="appearance" value="a" :checked="selected === 'a'" @change="choose('a')">
        <span class="appearance-preview preview-a" aria-hidden="true"><span class="preview-header"><i></i><i></i></span><span class="preview-page"><i class="preview-title"></i><i class="preview-balance"></i><i class="preview-row"></i><i class="preview-row"></i></span></span>
        <span class="appearance-option-copy"><strong>暖纸苔绿</strong><span class="appearance-option-subtitle">A · 默认</span></span>
      </label>
      <label class="appearance-option" :class="{ selected: selected === 'b' }">
        <input type="radio" name="appearance" value="b" :checked="selected === 'b'" @change="choose('b')">
        <span class="appearance-preview preview-b" aria-hidden="true"><span class="preview-header"><i></i><i></i></span><span class="preview-page"><i class="preview-title"></i><i class="preview-balance"></i><i class="preview-row"></i><i class="preview-row"></i></span></span>
        <span class="appearance-option-copy"><strong>晨雾墨蓝</strong><span class="appearance-option-subtitle">B</span></span>
      </label>
      <label class="appearance-option" :class="{ selected: selected === 'c' }">
        <input type="radio" name="appearance" value="c" :checked="selected === 'c'" @change="choose('c')">
        <span class="appearance-preview preview-c" aria-hidden="true"><span class="preview-header"><i></i><i></i></span><span class="preview-page"><i class="preview-title"></i><i class="preview-balance"></i><i class="preview-row"></i><i class="preview-row"></i></span></span>
        <span class="appearance-option-copy"><strong>暖杏陶土</strong><span class="appearance-option-subtitle">C</span></span>
      </label>
    </fieldset>
    <p class="appearance-note">选择会保存在当前浏览器，下次打开时继续使用。</p><p v-if="notice" class="appearance-notice" role="status">{{ notice }}</p>
    <div class="appearance-actions"><button type="button" class="primary" @click="close">完成</button></div>
  </dialog>
</template>
<style scoped>
.appearance-trigger{display:inline-flex;align-items:center;gap:10px;min-height:44px;padding:10px 12px;background:transparent;color:var(--muted);font-size:14px;border:1px solid transparent;text-align:left;white-space:nowrap}
.appearance-trigger:hover{background:var(--accent-soft);color:var(--accent)}
.appearance-trigger svg{width:19px;height:19px;flex:none}
.appearance-dialog{width:min(520px,calc(100% - 32px));max-height:calc(100dvh - 32px);overflow-y:auto;padding:28px;border:1px solid var(--line-strong);border-radius:var(--radius-modal);background:var(--surface);color:var(--ink);box-shadow:var(--shadow-modal)}
.appearance-dialog::backdrop{background:rgba(35,32,27,.25);backdrop-filter:blur(3px)}
.appearance-heading{display:flex;align-items:center;justify-content:space-between;gap:16px}
.appearance-heading h2{font-size:24px;line-height:1.4;font-weight:600;letter-spacing:-.025em}
.appearance-close{display:grid;place-items:center;width:44px;height:44px;flex:none;padding:0;border:1px solid var(--line);border-radius:50%;background:var(--surface);color:var(--muted);font-size:25px}
.appearance-close:hover{color:var(--ink);background:var(--page)}
.appearance-intro{font-size:14px;line-height:1.8;color:var(--muted);margin:12px 0 20px}
.appearance-options{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0;padding:0;border:0}
.appearance-option{position:relative;display:flex;flex-direction:column;gap:12px;align-items:stretch;padding:10px;min-width:0;border:1px solid var(--line);border-radius:var(--radius-card);cursor:pointer;background:var(--surface)}
.appearance-option:hover{border-color:var(--field-border)}
.appearance-option.selected{border-color:var(--accent);background:var(--surface-subtle)}
.appearance-option input{position:absolute;right:17px;top:17px;z-index:1;width:18px;height:18px;min-height:18px;margin:0;padding:0;accent-color:var(--accent)}
.appearance-option:has(input:focus-visible){border-color:var(--accent);outline:2px solid transparent;outline-offset:2px;box-shadow:var(--focus-ring)}
.appearance-preview{height:88px;display:grid;grid-template-rows:20px 1fr;overflow:hidden;border:1px solid var(--border-hairline);border-radius:var(--radius-control);pointer-events:none}
.appearance-preview i{display:block;border-radius:3px}
.preview-a{background:#FAF8F4}.preview-a .preview-header{background:#F3F0E9}.preview-a .preview-header i:first-child{background:#245947}.preview-a .preview-balance{background:#E8F3EE}
.preview-b{background:#F6F8FB}.preview-b .preview-header{background:#EEF2F7}.preview-b .preview-header i:first-child{background:#2E4A6B}.preview-b .preview-balance{background:#EBF1F8}
.preview-c{background:#FBF7F2}.preview-c .preview-header{background:#F4EDE5}.preview-c .preview-header i:first-child{background:#B85A3A}.preview-c .preview-balance{background:#F9ECE6}
.preview-header{display:flex;align-items:center;gap:6px;padding:0 8px}.preview-header i:first-child{width:10px;height:10px;border-radius:50%}.preview-header i:last-child{width:24px;height:4px;background:#c9c5bd}
.preview-page{display:flex;flex-direction:column;gap:5px;padding:8px;min-width:0}.preview-title{height:4px;width:38%;background:#77736d}.preview-balance{height:18px}.preview-row{height:6px;background:#fff;border-bottom:1px solid var(--border-hairline)}
.appearance-option-copy{display:grid;gap:3px;min-width:0}.appearance-option-copy strong{font-size:13px;font-weight:600;line-height:1.5;color:var(--ink)}.appearance-option-subtitle{color:var(--muted);font-size:11px;line-height:1.5}
.appearance-note{color:var(--muted);font-size:12px;line-height:1.8;margin-top:16px}.appearance-notice{font-size:13px;line-height:1.8;color:var(--ink);background:var(--accent-soft);padding:11px 13px;border-radius:var(--radius-control);margin-top:14px;overflow-wrap:anywhere}
.appearance-actions{display:flex;justify-content:flex-end;margin-top:20px;padding-top:16px;border-top:1px solid var(--line)}.appearance-actions .primary{min-width:104px;min-height:44px}
@media(max-width:500px){.appearance-dialog{padding:24px 20px}.appearance-options{grid-template-columns:1fr;gap:10px}.appearance-option{display:grid;grid-template-columns:96px minmax(0,1fr);gap:12px;padding:10px;align-items:center}.appearance-preview{height:72px}.appearance-option input{right:12px;top:12px;width:16px;height:16px;min-height:16px}.appearance-option-copy{padding-right:18px}.appearance-heading h2{font-size:22px}}
</style>
