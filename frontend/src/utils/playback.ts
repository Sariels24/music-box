export function isMobileDevice(): boolean {
  if (typeof navigator === 'undefined') return false;
  return /Android|iPhone|iPad|iPod|Mobile|HarmonyOS/i.test(navigator.userAgent);
}

/**
 * Direct QQ Music mobile App URL Scheme to play a single song without stopping at the H5 download banner.
 */
export function buildMobileSongScheme(song: { song_mid: string; song_id?: string | null }): string {
  const entry: Record<string, string> = { type: '0', songmid: song.song_mid };
  if (song.song_id) {
    entry.songid = String(song.song_id);
  }
  const payload = JSON.stringify({ song: [entry], action: 'play' });
  return `qqmusic://qq.com/media/playSonglist?p=${encodeURIComponent(payload)}`;
}

/**
 * Direct QQ Music mobile App URL Scheme to open/play a playlist by dissId/tid.
 */
export function buildMobilePlaylistScheme(tid: string): string {
  const payload = JSON.stringify({ id: String(tid), type: '2', action: 'play' });
  return `qqmusic://qq.com/media/playSonglist?p=${encodeURIComponent(payload)}`;
}

export function pickSongPlayUrl(song: {
  song_mid: string;
  song_id?: string | null;
  h5_url: string;
  desktop_url: string;
}): string {
  return isMobileDevice() ? buildMobileSongScheme(song) : song.desktop_url;
}

export function pickPlaylistPlayUrl(pl: {
  qq_tid?: string | null;
  tid?: string | null;
  h5_url: string | null;
  desktop_url?: string | null;
}): string | null {
  if (isMobileDevice()) {
    const tid = pl.qq_tid || pl.tid;
    if (tid) return buildMobilePlaylistScheme(tid);
    return pl.h5_url || pl.desktop_url || null;
  }
  return pl.desktop_url || pl.h5_url || null;
}
