import type { AppearanceStorage } from './appearance.ts';

export interface AvatarPalette { bg: string; fg: string; }

export const AVATAR_PALETTES: readonly AvatarPalette[] = [
  { bg: '#E3F2EC', fg: '#1F6E50' },
  { bg: '#FCEEE6', fg: '#C2592B' },
  { bg: '#EBF2FC', fg: '#2E64B5' },
  { bg: '#F4ECFA', fg: '#7347C7' },
  { bg: '#FDF4DE', fg: '#A87616' },
  { bg: '#FBEBF0', fg: '#B84266' },
];

export function memberAvatarPalette(name: string): AvatarPalette {
  const normalizedName = name.trim();
  if (!normalizedName) return AVATAR_PALETTES[0]!;

  let hash = 0x811c9dc5;
  for (const byte of new TextEncoder().encode(normalizedName)) {
    hash ^= byte;
    hash = Math.imul(hash, 0x01000193);
  }
  return AVATAR_PALETTES[(hash >>> 0) % AVATAR_PALETTES.length]!;
}

export function memberInitial(name: string): string {
  const initial = Array.from(name.trim())[0];
  if (!initial) return '?';
  return /^[a-z]$/i.test(initial) ? initial.toUpperCase() : initial;
}

export const LEDGER_COVER_STORAGE_KEY = 'heji.ledgerCovers';

export const LEDGER_COVER_PRESETS = ['📒', '🌿', '🍲', '🏠', '🏕️', '✈️', '☕', '🎉'] as const;

export function defaultLedgerCover(name: string): string {
  if (/游|旅|行|西湖|海/.test(name)) return '🌿';
  if (/饭|吃|火锅|聚/.test(name)) return '🍲';
  if (/租|家|宿/.test(name)) return '🏠';
  if (/周末|露营/.test(name)) return '🏕️';
  return '📒';
}

export function resolveLedgerCover(bookId: string, name: string, storage?: AppearanceStorage): string {
  if (!storage) return defaultLedgerCover(name);
  try {
    const saved = storage.getItem(LEDGER_COVER_STORAGE_KEY);
    if (saved) {
      const mappings: unknown = JSON.parse(saved);
      if (mappings && typeof mappings === 'object' && !Array.isArray(mappings)) {
        const emoji = (mappings as Record<string, unknown>)[bookId];
        if (typeof emoji === 'string' && (LEDGER_COVER_PRESETS as readonly string[]).includes(emoji)) return emoji;
      }
    }
  } catch {
    return defaultLedgerCover(name);
  }
  return defaultLedgerCover(name);
}

export function saveLedgerCover(bookId: string, emoji: string, storage?: AppearanceStorage): boolean {
  if (!bookId.trim() || !(LEDGER_COVER_PRESETS as readonly string[]).includes(emoji) || !storage) return false;
  try {
    let mappings: Record<string, unknown> = {};
    const saved = storage.getItem(LEDGER_COVER_STORAGE_KEY);
    if (saved) {
      try {
        const parsed: unknown = JSON.parse(saved);
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) mappings = parsed as Record<string, unknown>;
      } catch {
        mappings = {};
      }
    }
    storage.setItem(LEDGER_COVER_STORAGE_KEY, JSON.stringify({ ...mappings, [bookId]: emoji }));
    return true;
  } catch {
    return false;
  }
}
