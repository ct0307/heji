import { encode } from 'uqr';
import { invitationTokenFromLink } from './invitation-link.ts';

function parseInvitationOrigin(origin: string): URL | null {
  if (/[\u0000-\u001f\u007f-\u009f\\@?#]/.test(origin)
    || !/^https?:\/\/[^/\\?#\s@]+\/?$/i.test(origin)) return null;

  try {
    const url = new URL(origin);
    if (url.pathname !== '/' || url.search !== '' || url.hash !== ''
      || url.username !== '' || url.password !== '') return null;
    return url;
  } catch {
    return null;
  }
}

function isLoopbackHost(url: URL): boolean {
  // URL 会规范化 IPv4、展开的 IPv6 和 IPv4 映射地址。
  const host = url.hostname.replace(/\.$/, '').toLowerCase();
  return host === 'localhost' || host.endsWith('.localhost')
    || host.startsWith('127.') && /^127(?:\.\d{1,3}){3}$/.test(host)
    || host === '0.0.0.0' || host === '[::1]' || host === '[::]'
    || /^\[::ffff:7f[\da-f]{2}:[\da-f]{1,4}\]$/.test(host);
}

export function isLoopbackOrigin(origin: string): boolean {
  const url = parseInvitationOrigin(origin);
  return url === null || isLoopbackHost(url);
}

export function buildInvitationQr(link: string, origin: string): { size: number; path: string; isLoopback: boolean } | null {
  const source = parseInvitationOrigin(origin);
  if (source === null || link !== link.trim() || invitationTokenFromLink(link, origin) === null) return null;

  try {
    const qr = encode(link, { ecc: 'M', border: 4 });
    const commands: string[] = [];
    qr.data.forEach((row, y) => {
      row.forEach((black, x) => {
        if (black) commands.push(`M${x} ${y}h1v1h-1z`);
      });
    });
    return { size: qr.size, path: commands.join(''), isLoopback: isLoopbackHost(source) };
  } catch {
    return null;
  }
}
