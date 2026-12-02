export function invitationTokenFromLink(value: string, origin: string): string | null {
  try {
    const trimmed = value.trim();
    // 链接仅允许首尾空白；origin 不允许任何位置出现控制字符。
    const controlCharacters = /[\u0000-\u001f\u007f]/;
    if (controlCharacters.test(trimmed) || controlCharacters.test(origin)) return null;

    const source = new URL(origin);
    // 同时检查原始形态，避免路径规范化或空查询/hash 掩盖非法来源。
    if (!/^https?:\/\/[^/?#]+\/?$/i.test(origin)
      || (source.protocol !== 'http:' && source.protocol !== 'https:')
      || source.pathname !== '/' || source.search !== '' || source.hash !== ''
      || source.username !== '' || source.password !== '') return null;

    const url = new URL(trimmed);
    // URL.search 无法区分没有查询和孤立的问号，需检查 hash 之前的原文。
    const hashIndex = trimmed.indexOf('#');
    // 从原文提取路径，拒绝点段、编码或反斜杠规范化后的 /join。
    const rawPath = /^https?:\/\/[^/\\?#]+(\/[^?#]*)$/i.exec(trimmed.slice(0, hashIndex))?.[1];
    if (hashIndex < 0 || trimmed.slice(0, hashIndex).includes('?')
      || rawPath !== '/join'
      || url.origin !== source.origin
      || url.username !== '' || url.password !== ''
      || url.pathname !== '/join' || url.search !== ''
      || !url.hash.startsWith('#')) return null;

    // 使用原始 hash，拒绝 URL 解析时会被移除的内部控制字符。
    const token = trimmed.slice(hashIndex + 1);
    return /^[A-Za-z0-9_-]{43}$/.test(token) ? token : null;
  } catch {
    return null;
  }
}
