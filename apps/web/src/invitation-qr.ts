import { encode } from 'uqr';
import { invitationTokenFromLink } from './invitation-link.ts';

export function isLoopbackOrigin(origin: string): boolean {
  if (!origin.trim() || /[\u0000-\u001f\u007f-\u009f]/.test(origin)) return true;
  try {
    const url = new URL(origin);
    if (!/^https?:\/\/[^/\\?#@]+\/?$/i.test(origin)) return true;

    // URL 会规范化 IPv4、展开的 IPv6 和 IPv4 映射地址。
    const host = url.hostname.replace(/\.$/, '').toLowerCase();
    return host === 'localhost' || host.endsWith('.localhost')
      || host.startsWith('127.') && /^127(?:\.\d{1,3}){3}$/.test(host)
      || host === '0.0.0.0' || host === '[::1]' || host === '[::]'
      || /^\[::ffff:7f[\da-f]{2}:[\da-f]{1,4}\]$/.test(host);
  } catch {
    return true;
  }
}

export function buildInvitationQr(link: string, origin: string): { size: number; path: string; isLoopback: boolean } | null {
  if (invitationTokenFromLink(link, origin) === null) return null;

  try {
    const qr = encode(link.trim(), { ecc: 'M', border: 4 });
    const commands: string[] = [];
    qr.data.forEach((row, y) => {
      row.forEach((black, x) => {
        if (black) commands.push(`M${x} ${y}h1v1h-1z`);
      });
    });
    return { size: qr.size, path: commands.join(''), isLoopback: isLoopbackOrigin(origin) };
  } catch {
    return null;
  }
}
