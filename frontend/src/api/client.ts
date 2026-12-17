import type {
  AIConfig,
  AITagJobState,
  AnalyticsDetails,
  EnrichJobState,
  NetworkInfo,
  Playlist,
  QQSearchResponse,
  QQSearchSong,
  ScheduleConfig,
  SmartPlaylist,
  SmartPlaylistDetail,
  SmartRule,
  Song,
  SongListResponse,
  SyncRun,
  TagDimension,
  TagItem,
  WritebackPreview,
} from '../types';

export const PIN_STORAGE_KEY = 'musicbox_lan_pin';

export function getSavedPin(): string {
  try {
    return localStorage.getItem(PIN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function savePin(pin: string): void {
  try {
    if (pin) localStorage.setItem(PIN_STORAGE_KEY, pin);
    else localStorage.removeItem(PIN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const pin = getSavedPin();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((init?.headers as Record<string, string>) || {}),
  };
  if (pin) {
    headers['X-MusicBox-Pin'] = pin;
  }

  const res = await fetch(path, {
    ...init,
    headers,
  });
  if (res.status === 401 && path !== '/api/system/security/verify-pin') {
    window.dispatchEvent(new CustomEvent('musicbox:pin-required'));
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || JSON.stringify(data);
    } catch {
      const txt = await res.text();
      if (txt) detail = txt;
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export interface SongQueryParams {
  q?: string;
  is_liked?: boolean;
  ai_status?: string;
  playlist_dir_id?: string;
  year_min?: number;
  year_max?: number;
  rating_min?: number;
  includeTags?: Record<string, string[]>;
  excludeTags?: Record<string, string[]>;
  sort?: string;
  offset?: number;
  limit?: number;
}

export const api = {
  health: () => apiFetch<{ status: string; read_only_mode: boolean; version: string }>('/api/health'),

  qqStatus: () =>
    apiFetch<{ ok: boolean; logged_in: boolean; needs_login: boolean; read_only_mode: boolean; qqmusic: Record<string, unknown> | null }>(
      '/api/qq/status'
    ),

  listPlaylists: () => apiFetch<Playlist[]>('/api/playlists'),

  listDimensions: () => apiFetch<TagDimension[]>('/api/tags/dimensions'),

  listSongs: (params: SongQueryParams) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set('q', params.q);
    if (params.is_liked !== undefined) sp.set('is_liked', String(params.is_liked));
    if (params.ai_status) sp.set('ai_status', params.ai_status);
    if (params.playlist_dir_id) sp.set('playlist_dir_id', params.playlist_dir_id);
    if (params.year_min !== undefined) sp.set('year_min', String(params.year_min));
    if (params.year_max !== undefined) sp.set('year_max', String(params.year_max));
    if (params.rating_min !== undefined) sp.set('rating_min', String(params.rating_min));
    if (params.sort) sp.set('sort', params.sort);
    if (params.offset !== undefined) sp.set('offset', String(params.offset));
    if (params.limit !== undefined) sp.set('limit', String(params.limit));

    if (params.includeTags) {
      for (const [dim, names] of Object.entries(params.includeTags)) {
        if (names.length > 0) sp.append('tag_filters', `${dim}:${names.join(',')}`);
      }
    }
    if (params.excludeTags) {
      for (const [dim, names] of Object.entries(params.excludeTags)) {
        if (names.length > 0) sp.append('exclude_tags', `${dim}:${names.join(',')}`);
      }
    }
    return apiFetch<SongListResponse>(`/api/songs?${sp.toString()}`);
  },

  getSong: (songMid: string) => apiFetch<Song>(`/api/songs/${encodeURIComponent(songMid)}`),

  patchSong: (songMid: string, body: { rating?: number; clear_rating?: boolean; notes?: string }) =>
    apiFetch<Song>(`/api/songs/${encodeURIComponent(songMid)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  setSongDimensionTags: (songMid: string, dimensionId: string, tagIds: number[], lock = true) =>
    apiFetch<Song>(`/api/songs/${encodeURIComponent(songMid)}/dimensions/${encodeURIComponent(dimensionId)}`, {
      method: 'PUT',
      body: JSON.stringify({ tag_ids: tagIds, lock }),
    }),

  lockSongDimension: (songMid: string, dimensionId: string) =>
    apiFetch<Song>(`/api/songs/${encodeURIComponent(songMid)}/locks/${encodeURIComponent(dimensionId)}`, {
      method: 'POST',
    }),

  unlockSongDimension: (songMid: string, dimensionId: string) =>
    apiFetch<Song>(`/api/songs/${encodeURIComponent(songMid)}/locks/${encodeURIComponent(dimensionId)}`, {
      method: 'DELETE',
    }),

  createDimension: (body: { name: string; is_multi_select: boolean; is_ai_managed: boolean }) =>
    apiFetch<TagDimension>('/api/tags/dimensions', { method: 'POST', body: JSON.stringify(body) }),

  updateDimension: (
    dimensionId: string,
    body: { name?: string; is_ai_managed?: boolean; is_visible?: boolean; is_multi_select?: boolean }
  ) =>
    apiFetch<TagDimension>(`/api/tags/dimensions/${encodeURIComponent(dimensionId)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  deleteDimension: (dimensionId: string) =>
    apiFetch<{ deleted: string }>(`/api/tags/dimensions/${encodeURIComponent(dimensionId)}`, { method: 'DELETE' }),

  createTag: (body: { dimension_id: string; name: string; color?: string }) =>
    apiFetch<TagItem>('/api/tags', { method: 'POST', body: JSON.stringify(body) }),

  updateTag: (tagId: number, body: { name?: string; color?: string }) =>
    apiFetch<TagItem>(`/api/tags/${tagId}`, { method: 'PATCH', body: JSON.stringify(body) }),

  deleteTag: (tagId: number) => apiFetch<{ deleted: number }>(`/api/tags/${tagId}`, { method: 'DELETE' }),

  syncReadonly: (body: { include_playlists?: boolean; enrich_metadata?: boolean; enrich_limit?: number }) =>
    apiFetch<SyncRun>('/api/sync/readonly', { method: 'POST', body: JSON.stringify(body) }),

  listSyncRuns: () => apiFetch<SyncRun[]>('/api/sync/runs'),

  exportBackup: () =>
    apiFetch<{ backup_dir: string; song_count: number; json_path: string; csv_path: string; sqlite_path: string | null }>(
      '/api/backups/export',
      { method: 'POST' }
    ),

  analyticsDetails: () => apiFetch<AnalyticsDetails>('/api/analytics/details'),

  getAIConfig: () => apiFetch<AIConfig>('/api/settings/ai'),

  updateAIConfig: (body: {
    provider_preset?: string;
    base_url?: string;
    api_key?: string;
    clear_api_key?: boolean;
    model?: string;
    batch_size?: number;
    concurrency?: number;
    custom_prompt?: string;
  }) => apiFetch<AIConfig>('/api/settings/ai', { method: 'PUT', body: JSON.stringify(body) }),

  testAIConfig: () =>
    apiFetch<{ ok: boolean; model: string; response: unknown }>('/api/settings/ai/test', { method: 'POST' }),

  startAITagging: (body: { scope: string; song_mids?: string[]; limit?: number }) =>
    apiFetch<AITagJobState>('/api/ai/tag/start', { method: 'POST', body: JSON.stringify(body) }),

  getAITaggingStatus: () => apiFetch<AITagJobState>('/api/ai/tag/status'),

  cancelAITagging: () => apiFetch<{ cancel_requested: boolean; state: AITagJobState }>('/api/ai/tag/cancel', { method: 'POST' }),

  resetAITags: () =>
    apiFetch<{ deleted_ai_tags: number; reset_songs: number }>('/api/ai/tags/reset', { method: 'POST' }),

  startEnrichment: (max_songs?: number, scope: 'unenriched' | 'liked_only' | 'all' = 'unenriched') =>
    apiFetch<EnrichJobState>('/api/sync/enrich/start', {
      method: 'POST',
      body: JSON.stringify({ ...(max_songs ? { max_songs } : {}), scope }),
    }),

  getEnrichmentStatus: () => apiFetch<EnrichJobState>('/api/sync/enrich/status'),

  cancelEnrichment: () =>
    apiFetch<{ cancel_requested: boolean; state: EnrichJobState }>('/api/sync/enrich/cancel', { method: 'POST' }),

  // Phase 3: Smart Playlists & Guarded Write-Back
  listSmartPlaylists: () => apiFetch<SmartPlaylist[]>('/api/smart-playlists'),

  getSmartPlaylist: (id: number, limit = 100) =>
    apiFetch<SmartPlaylistDetail>(`/api/smart-playlists/${id}?limit=${limit}`),

  createSmartPlaylist: (body: {
    name: string;
    description?: string;
    match_mode: 'ALL' | 'ANY';
    rules: SmartRule[];
    auto_include_new: boolean;
    sync_to_qq: boolean;
  }) => apiFetch<SmartPlaylist>('/api/smart-playlists', { method: 'POST', body: JSON.stringify(body) }),

  updateSmartPlaylist: (
    id: number,
    body: {
      name: string;
      description?: string;
      match_mode: 'ALL' | 'ANY';
      rules: SmartRule[];
      auto_include_new: boolean;
      sync_to_qq: boolean;
    }
  ) => apiFetch<SmartPlaylist>(`/api/smart-playlists/${id}`, { method: 'PUT', body: JSON.stringify(body) }),

  deleteSmartPlaylist: (id: number) =>
    apiFetch<{ deleted: number; note: string }>(`/api/smart-playlists/${id}`, { method: 'DELETE' }),

  previewSmartRules: (match_mode: 'ALL' | 'ANY', rules: SmartRule[], limit = 25) =>
    apiFetch<{ total: number; items: Song[] }>('/api/smart-playlists/preview-rules', {
      method: 'POST',
      body: JSON.stringify({ match_mode, rules, limit }),
    }),

  getWritebackStatus: () =>
    apiFetch<{ logged_in: boolean; write_enabled: boolean; detail: string }>('/api/writeback/status'),

  runWritebackProbe: () =>
    apiFetch<{ ok: boolean; probe: Record<string, unknown> }>('/api/writeback/probe', { method: 'POST' }),

  previewSmartSync: (id: number, remove_extraneous = false) =>
    apiFetch<WritebackPreview>(`/api/smart-playlists/${id}/sync-preview`, {
      method: 'POST',
      body: JSON.stringify({ remove_extraneous }),
    }),

  applySmartSync: (id: number, preview_hash: string, remove_extraneous = false) =>
    apiFetch<{
      smart_playlist_id: number;
      name: string;
      qq_dir_id: string;
      qq_tid: string | null;
      added: number;
      removed: number;
      h5_url: string | null;
      desktop_url: string | null;
      synchronized: boolean;
    }>(`/api/smart-playlists/${id}/sync-apply`, {
      method: 'POST',
      body: JSON.stringify({ preview_hash, remove_extraneous }),
    }),

  // Phase 3: Scheduler & Network / LAN Security
  getSchedule: () => apiFetch<ScheduleConfig>('/api/system/schedule'),

  updateSchedule: (body: {
    enabled?: boolean;
    interval_minutes?: number;
    auto_enrich?: boolean;
    auto_sync_smart_playlists?: boolean;
  }) => apiFetch<ScheduleConfig>('/api/system/schedule', { method: 'PUT', body: JSON.stringify(body) }),

  runScheduleNow: () => apiFetch<Record<string, unknown>>('/api/system/schedule/run-now', { method: 'POST' }),

  getNetworkInfo: () => apiFetch<NetworkInfo>('/api/system/network'),

  setLanPin: (body: { pin?: string; clear_pin?: boolean }) =>
    apiFetch<{ pin_enabled: boolean }>('/api/system/security/pin', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),

  verifyLanPin: (pin: string) =>
    apiFetch<{ ok: boolean }>('/api/system/security/verify-pin', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    }),

  // Online QQ Music Search & Collect
  searchQQMusic: (q: string, page = 1, page_size = 20) => {
    const sp = new URLSearchParams({ q, page: String(page), page_size: String(page_size) });
    return apiFetch<QQSearchResponse>(`/api/qq/search?${sp.toString()}`);
  },

  getQQLyrics: (mid: string) =>
    apiFetch<{ mid: string; lyric: string }>(`/api/qq/songs/${encodeURIComponent(mid)}/lyrics`),

  collectQQSong: (song: QQSearchSong, target_dir_id: string) =>
    apiFetch<{
      ok: boolean;
      song_mid: string;
      title: string;
      added_to_qq: boolean;
      target_dir_id: string;
      target_playlist_name: string;
    }>('/api/qq/collect', {
      method: 'POST',
      body: JSON.stringify({
        song: {
          mid: song.mid,
          song_id: song.song_id,
          song_type: song.song_type,
          name: song.name,
          singers: song.singers,
          album: song.album,
          album_mid: song.album_mid,
          duration_seconds: song.duration_seconds,
        },
        target_dir_id,
      }),
    }),
};
