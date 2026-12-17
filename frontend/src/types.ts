export interface TagItem {
  id: number;
  dimension_id: string;
  name: string;
  color: string | null;
  is_builtin: boolean;
  sort_order: number;
}

export interface TagDimension {
  id: string;
  name: string;
  is_multi_select: boolean;
  is_ai_managed: boolean;
  is_visible: boolean;
  is_builtin: boolean;
  sort_order: number;
  tags: TagItem[];
}

export interface SongTag {
  tag_id: number;
  dimension_id: string;
  name: string;
  source: 'rule' | 'ai' | 'manual' | string;
  confidence: number | null;
}

export interface Song {
  song_mid: string;
  song_id: string | null;
  title: string;
  subtitle: string | null;
  singer_names: string;
  album_mid: string | null;
  album_name: string | null;
  duration_sec: number | null;
  release_date: string | null;
  release_year: number | null;
  qq_language: string | null;
  is_liked: boolean;
  liked_order: number | null;
  rating: number | null;
  notes: string | null;
  ai_status: 'pending' | 'tagged' | 'needs_review' | 'failed' | string;
  ai_confidence: number | null;
  ai_reason: string | null;
  enriched_at: string | null;
  first_seen_at: string;
  tags: SongTag[];
  locked_dimensions: string[];
  h5_url: string;
  desktop_url: string;
}

export interface SongListResponse {
  total: number;
  offset: number;
  limit: number;
  items: Song[];
}

export interface Playlist {
  dir_id: string;
  tid: string | null;
  name: string;
  is_liked_playlist: boolean;
  song_count: number;
  last_synced_at: string | null;
  h5_url: string | null;
}

export interface SyncRun {
  id: number;
  run_type: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  stats: Record<string, unknown>;
  error_message: string | null;
  qq_export_id: string | null;
}

export interface AIProviderPreset {
  id: string;
  name: string;
  base_url: string;
  default_model: string;
}

export interface AIConfig {
  provider_preset: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_masked: string;
  batch_size: number;
  concurrency: number;
  custom_prompt: string;
  presets: AIProviderPreset[];
}

export interface AITagJobState {
  status: 'idle' | 'running' | 'completed' | 'cancelled' | 'failed';
  sync_run_id: number | null;
  total: number;
  processed: number;
  succeeded: number;
  failed: number;
  skipped_locked_dims: number;
  current_batch: number;
  total_batches: number;
  error: string | null;
  recent_results: Array<{
    song_mid: string;
    title: string;
    applied_tags: number;
    skipped_locked_dims: number;
    confidence: number;
    ai_status: string;
  }>;
}

export interface EnrichJobState {
  status: 'idle' | 'running' | 'completed' | 'cancelled' | 'failed';
  total: number;
  processed: number;
  enriched: number;
  errors: number;
  error: string | null;
}

export interface AnalyticsDetails {
  overview: {
    total_songs: number;
    liked_songs: number;
    enriched_songs: number;
    uncategorized_songs: number;
    playlist_count: number;
    unorganized_liked_songs: number;
    duplicate_title_groups: number;
    duplicate_samples: Array<{ title: string; singer_names: string; count: number }>;
  };
  ai_status_counts: Record<string, number>;
  locked_songs_count: number;
  distributions: Array<{
    dimension_id: string;
    dimension_name: string;
    items: Array<{ name: string; count: number }>;
  }>;
  top_singers: Array<{ name: string; count: number }>;
  playlists: Array<{ dir_id: string; name: string; song_count: number; is_liked: boolean }>;
}

export interface SmartRule {
  field: string;
  op: string;
  value: unknown;
}

export interface SmartPlaylist {
  id: number;
  name: string;
  description: string | null;
  match_mode: 'ALL' | 'ANY';
  rules: SmartRule[];
  auto_include_new: boolean;
  sync_to_qq: boolean;
  keep_original_liked: boolean;
  qq_dir_id: string | null;
  qq_tid: string | null;
  h5_url: string | null;
  desktop_url: string | null;
  matched_count: number;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SmartPlaylistDetail extends SmartPlaylist {
  total: number;
  songs: Song[];
}

export interface WritebackPreview {
  smart_playlist_id: number;
  smart_playlist_name: string;
  write_enabled: boolean;
  write_capability_detail: string;
  will_create_playlist: boolean;
  target_dir_id: string | null;
  target_tid: string | null;
  total_matched: number;
  skipped_missing_id: number;
  current_qq_count: number;
  add_count: number;
  remove_count: number;
  remove_extraneous: boolean;
  preview_hash: string;
  to_add_samples: Array<{ song_mid: string; title: string; singer_names: string }>;
  to_remove_samples: Array<{ song_mid: string; title: string; singer_names: string }>;
}

export interface ScheduleConfig {
  enabled: boolean;
  interval_minutes: number;
  auto_enrich: boolean;
  auto_sync_smart_playlists: boolean;
  running_pipeline: boolean;
  last_run_at: string | null;
  last_summary: Record<string, unknown> | null;
}

export interface NetworkInfo {
  port: number;
  lan_ips: string[];
  lan_urls: string[];
  pin_enabled: boolean;
  lan_script: string;
}

export interface QQSearchSong {
  mid: string;
  song_id: number | null;
  song_type: number;
  name: string;
  singers: string[];
  singer_names: string;
  album: string;
  album_mid: string;
  duration_seconds: number;
  in_library: boolean;
  is_liked: boolean;
  h5_url: string;
  desktop_url: string;
}

export interface QQSearchResponse {
  query: string;
  page: number;
  page_size: number;
  total: number;
  items: QQSearchSong[];
}
