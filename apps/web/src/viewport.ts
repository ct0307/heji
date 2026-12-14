export interface ViewportMetrics {
  visualHeight: number;
  keyboardInset: number;
  keyboardOpen: boolean;
}

export function computeViewportMetrics(
  layoutHeight: number,
  visualHeight: number,
  offsetTop = 0,
  scale = 1,
): ViewportMetrics {
  const safeVisual = Math.max(0, Math.round(visualHeight));
  // 双指放大页面（scale > 1.05）也会缩小 visualViewport.height，不应误判为软键盘弹出并隐藏底栏。
  if (scale > 1.05) {
    return {
      visualHeight: safeVisual,
      keyboardInset: 0,
      keyboardOpen: false,
    };
  }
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
      ? computeViewportMetrics(window.innerHeight, vv.height, vv.offsetTop, vv.scale)
      : computeViewportMetrics(window.innerHeight, window.innerHeight, 0, 1);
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
