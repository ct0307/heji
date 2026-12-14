export interface ViewportMetrics {
  visualHeight: number;
  keyboardInset: number;
  keyboardOpen: boolean;
}

export function computeViewportMetrics(
  layoutHeight: number,
  visualHeight: number,
  offsetTop = 0,
): ViewportMetrics {
  const safeVisual = Math.max(0, Math.round(visualHeight));
  const inset = Math.max(0, Math.round(layoutHeight - (visualHeight + offsetTop)));
  return {
    visualHeight: safeVisual,
    keyboardInset: inset,
    keyboardOpen: inset > 120,
  };
}

/** 监听 visualViewport 变化以同步软键盘高度与 --vvh 变量，防止移动端底栏与弹窗提交钮被遮挡。 */
export function bindVisualViewport(): () => void {
  if (typeof window === 'undefined' || typeof document === 'undefined') return () => {};
  const root = document.documentElement;
  const vv = window.visualViewport;

  const update = () => {
    const metrics = vv
      ? computeViewportMetrics(window.innerHeight, vv.height, vv.offsetTop)
      : computeViewportMetrics(window.innerHeight, window.innerHeight, 0);
    root.style.setProperty('--vvh', `${metrics.visualHeight}px`);
    root.style.setProperty('--kb-inset', `${metrics.keyboardInset}px`);
    root.dataset.keyboardOpen = metrics.keyboardOpen ? 'true' : 'false';
  };

  update();
  vv?.addEventListener('resize', update);
  vv?.addEventListener('scroll', update);
  window.addEventListener('resize', update);

  return () => {
    vv?.removeEventListener('resize', update);
    vv?.removeEventListener('scroll', update);
    window.removeEventListener('resize', update);
  };
}
