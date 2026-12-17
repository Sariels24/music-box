export function isMobileDevice(): boolean {
  if (typeof navigator === 'undefined') return false;
  return /Android|iPhone|iPad|iPod|Mobile|HarmonyOS/i.test(navigator.userAgent);
}

export function pickSongPlayUrl(song: { h5_url: string; desktop_url: string }): string {
  return isMobileDevice() ? song.h5_url : song.desktop_url;
}

export function pickPlaylistPlayUrl(pl: { h5_url: string | null; desktop_url?: string | null }): string | null {
  if (isMobileDevice()) return pl.h5_url || pl.desktop_url || null;
  return pl.desktop_url || pl.h5_url || null;
}
