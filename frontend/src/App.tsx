import { useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  Clock,
  Disc3,
  Globe,
  Heart,
  HelpCircle,
  ListMusic,
  Lock,
  Menu,
  Plus,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Tags,
  Wand2,
  X,
} from 'lucide-react';
import { api, savePin } from './api/client';
import { AnalyticsView } from './components/AnalyticsView';
import { LibraryView } from './components/LibraryView';
import { SearchView } from './components/SearchView';
import { SettingsView } from './components/SettingsView';
import { SmartPlaylistsView } from './components/SmartPlaylistsView';
import { SongDrawer } from './components/SongDrawer';
import { TagManagerView } from './components/TagManagerView';
import type { Playlist, SmartPlaylist, SmartRule, Song, TagDimension } from './types';

type ActiveSection =
  | { type: 'library'; preset: 'all' | 'liked' | 'recent' | 'pending' | 'needs_review' }
  | { type: 'playlist'; dirId: string; name: string }
  | { type: 'search' }
  | { type: 'smart'; id: number | null }
  | { type: 'analytics' }
  | { type: 'tags' }
  | { type: 'settings' };

export default function App() {
  const [section, setSection] = useState<ActiveSection>({ type: 'library', preset: 'all' });
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [dimensions, setDimensions] = useState<TagDimension[]>([]);
  const [playlists, setPlaylists] = useState<Playlist[]>([]);
  const [smartPlaylists, setSmartPlaylists] = useState<SmartPlaylist[]>([]);
  const [songs, setSongs] = useState<Song[]>([]);
  const [totalSongs, setTotalSongs] = useState(0);
  const [loadingSongs, setLoadingSongs] = useState(false);
  const [selectedSong, setSelectedSong] = useState<Song | null>(null);

  // Draft handoff from LibraryView -> SmartPlaylistsView
  const [smartDraftSeed, setSmartDraftSeed] = useState<{
    name: string;
    match_mode: 'ALL' | 'ANY';
    rules: SmartRule[];
  } | null>(null);
  const [onlineSearchSeed, setOnlineSearchSeed] = useState('');

  // Filters & query state
  const [searchInput, setSearchInput] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [sort, setSort] = useState('liked_order');
  const [page, setPage] = useState(1);
  const pageSize = 50;

  const [includeTags, setIncludeTags] = useState<Record<string, string[]>>({});
  const [excludeTags, setExcludeTags] = useState<Record<string, string[]>>({});
  const [yearMin, setYearMin] = useState('');
  const [yearMax, setYearMax] = useState('');
  const [ratingMin, setRatingMin] = useState<number | undefined>(undefined);

  const [syncingQuick, setSyncingQuick] = useState(false);
  const [toast, setToast] = useState<{ msg: string; tone: 'ok' | 'err' } | null>(null);

  // LAN PIN modal
  const [pinModalOpen, setPinModalOpen] = useState(false);
  const [pinPromptVal, setPinPromptVal] = useState('');
  const [pinErr, setPinErr] = useState('');

  const notify = useCallback((msg: string, tone: 'ok' | 'err' = 'ok') => {
    setToast({ msg, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    const handler = () => setPinModalOpen(true);
    window.addEventListener('musicbox:pin-required', handler);
    return () => window.removeEventListener('musicbox:pin-required', handler);
  }, []);

  // Debounce search input
  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 260);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const loadMetadata = useCallback(async () => {
    try {
      const [dims, pls, sps] = await Promise.all([
        api.listDimensions(),
        api.listPlaylists(),
        api.listSmartPlaylists(),
      ]);
      setDimensions(dims);
      setPlaylists(pls);
      setSmartPlaylists(sps);
    } catch (err) {
      notify(err instanceof Error ? err.message : '加载基础数据失败', 'err');
    }
  }, [notify]);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  const loadSongs = useCallback(async () => {
    if (section.type !== 'library' && section.type !== 'playlist') return;
    setLoadingSongs(true);
    try {
      const parsedMin = yearMin.trim() ? Number(yearMin.trim()) : undefined;
      const parsedMax = yearMax.trim() ? Number(yearMax.trim()) : undefined;

      let isLiked: boolean | undefined;
      let aiStatus: string | undefined;
      let playlistDirId: string | undefined;
      let effectiveSort = sort;

      if (section.type === 'library') {
        if (section.preset === 'liked') isLiked = true;
        if (section.preset === 'pending') aiStatus = 'pending';
        if (section.preset === 'needs_review') aiStatus = 'needs_review';
        if (section.preset === 'recent') effectiveSort = 'recent';
      } else {
        playlistDirId = section.dirId;
      }

      const res = await api.listSongs({
        q: debouncedQuery || undefined,
        is_liked: isLiked,
        ai_status: aiStatus,
        playlist_dir_id: playlistDirId,
        year_min: parsedMin && !Number.isNaN(parsedMin) ? parsedMin : undefined,
        year_max: parsedMax && !Number.isNaN(parsedMax) ? parsedMax : undefined,
        rating_min: ratingMin,
        includeTags,
        excludeTags,
        sort: effectiveSort,
        offset: (page - 1) * pageSize,
        limit: pageSize,
      });
      setSongs(res.items);
      setTotalSongs(res.total);
    } catch (err) {
      notify(err instanceof Error ? err.message : '加载歌曲列表失败', 'err');
    } finally {
      setLoadingSongs(false);
    }
  }, [
    section,
    debouncedQuery,
    yearMin,
    yearMax,
    ratingMin,
    includeTags,
    excludeTags,
    sort,
    page,
    notify,
  ]);

  useEffect(() => {
    void loadSongs();
  }, [loadSongs]);

  const handleToggleTag = (dimId: string, tagName: string, mode: 'include' | 'exclude') => {
    setPage(1);
    if (mode === 'include') {
      setExcludeTags((prev) => ({
        ...prev,
        [dimId]: (prev[dimId] ?? []).filter((n) => n !== tagName),
      }));
      setIncludeTags((prev) => {
        const cur = prev[dimId] ?? [];
        const next = cur.includes(tagName) ? cur.filter((n) => n !== tagName) : [...cur, tagName];
        return { ...prev, [dimId]: next };
      });
    } else {
      setIncludeTags((prev) => ({
        ...prev,
        [dimId]: (prev[dimId] ?? []).filter((n) => n !== tagName),
      }));
      setExcludeTags((prev) => {
        const cur = prev[dimId] ?? [];
        const next = cur.includes(tagName) ? cur.filter((n) => n !== tagName) : [...cur, tagName];
        return { ...prev, [dimId]: next };
      });
    }
  };

  const handleClearFilters = () => {
    setIncludeTags({});
    setExcludeTags({});
    setYearMin('');
    setYearMax('');
    setRatingMin(undefined);
    setPage(1);
  };

  const handleCreateSmartPlaylistFromFilters = () => {
    const builtRules: SmartRule[] = [];
    const nameParts: string[] = [];

    if (section.type === 'library' && section.preset === 'liked') {
      builtRules.push({ field: 'is_liked', op: 'eq', value: true });
    }
    if (yearMin.trim() || yearMax.trim()) {
      builtRules.push({
        field: 'year',
        op: 'between',
        value: [yearMin.trim() ? Number(yearMin.trim()) : null, yearMax.trim() ? Number(yearMax.trim()) : null],
      });
      nameParts.push(`${yearMin.trim() || ''}-${yearMax.trim() || ''}`);
    }
    for (const [dimId, names] of Object.entries(includeTags)) {
      if (names.length > 0) {
        builtRules.push({ field: `tag:${dimId}`, op: 'in', value: names });
        nameParts.push(names.join('/'));
      }
    }
    for (const [dimId, names] of Object.entries(excludeTags)) {
      if (names.length > 0) {
        builtRules.push({ field: `tag:${dimId}`, op: 'not_in', value: names });
      }
    }
    if (ratingMin) {
      builtRules.push({ field: 'rating', op: 'gte', value: ratingMin });
    }
    if (debouncedQuery) {
      builtRules.push({ field: 'singer', op: 'contains', value: debouncedQuery });
      nameParts.push(debouncedQuery);
    }

    setSmartDraftSeed({
      name: nameParts.length > 0 ? nameParts.slice(0, 3).join(' · ') : '我的智能歌单',
      match_mode: 'ALL',
      rules: builtRules,
    });
    setSection({ type: 'smart', id: null });
  };

  const handleSongUpdated = (updated: Song) => {
    setSelectedSong(updated);
    setSongs((prev) => prev.map((s) => (s.song_mid === updated.song_mid ? updated : s)));
  };

  const handleQuickRate = async (song: Song, star: number) => {
    try {
      const updated =
        song.rating === star
          ? await api.patchSong(song.song_mid, { clear_rating: true })
          : await api.patchSong(song.song_mid, { rating: star });
      handleSongUpdated(updated);
    } catch (err) {
      notify(err instanceof Error ? err.message : '评分失败', 'err');
    }
  };

  const handleQuickSync = async () => {
    setSyncingQuick(true);
    try {
      const run = await api.syncReadonly({ include_playlists: true, enrich_metadata: false });
      const removed = Number(run.stats.songs_removed ?? 0);
      notify(
        `同步完成：我喜欢 ${run.stats.liked_total ?? 0} 首，新增 ${run.stats.new_songs ?? 0} 首${removed > 0 ? `，清理已删 ${removed} 首` : ''}`
      );
      await loadMetadata();
      await loadSongs();
    } catch (err) {
      notify(err instanceof Error ? err.message : '同步失败，请检查 QQ 音乐登录态', 'err');
    } finally {
      setSyncingQuick(false);
    }
  };

  const handleJumpToFilter = (dimId: string, tagName: string) => {
    setIncludeTags({ [dimId]: [tagName] });
    setExcludeTags({});
    setYearMin('');
    setYearMax('');
    setRatingMin(undefined);
    setPage(1);
    setSection({ type: 'library', preset: 'all' });
  };

  const handleSubmitPin = async () => {
    setPinErr('');
    try {
      await api.verifyLanPin(pinPromptVal.trim());
      savePin(pinPromptVal.trim());
      setPinModalOpen(false);
      setPinPromptVal('');
      void loadMetadata();
      void loadSongs();
    } catch {
      setPinErr('口令不正确，请重试');
    }
  };

  const viewTitle = (() => {
    if (section.type === 'playlist') return `歌单 · ${section.name}`;
    if (section.type === 'library') {
      switch (section.preset) {
        case 'liked':
          return '我喜欢';
        case 'recent':
          return '最近收藏';
        case 'pending':
          return '待 AI 分类';
        case 'needs_review':
          return '低置信度待复核';
        default:
          return '全部歌曲';
      }
    }
    return '';
  })();

  const navBtn = (active: boolean) =>
    `flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs font-medium transition-colors ${
      active
        ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/25'
        : 'text-slate-300 hover:bg-slate-800/70 hover:text-white border border-transparent'
    }`;

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-teal-500 text-slate-950 shadow-md">
            <Disc3 className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">MusicBox</div>
            <div className="text-[11px] text-slate-400">私人音乐库</div>
          </div>
        </div>
        <button
          onClick={() => setMobileMenuOpen(false)}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {/* 我的曲库 */}
        <div>
          <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            我的曲库
          </div>
          <div className="space-y-1">
            <button
              onClick={() => {
                setSection({ type: 'library', preset: 'all' });
                setPage(1);
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'library' && section.preset === 'all')}
            >
              <span className="flex items-center gap-2">
                <Disc3 className="h-4 w-4" /> 全部歌曲
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'search' });
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'search')}
            >
              <span className="flex items-center gap-2">
                <Globe className="h-4 w-4 text-emerald-400" /> 全网搜歌
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'library', preset: 'liked' });
                setPage(1);
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'library' && section.preset === 'liked')}
            >
              <span className="flex items-center gap-2">
                <Heart className="h-4 w-4 text-rose-400" /> 我喜欢
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'library', preset: 'recent' });
                setPage(1);
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'library' && section.preset === 'recent')}
            >
              <span className="flex items-center gap-2">
                <Clock className="h-4 w-4" /> 最近收藏
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'library', preset: 'pending' });
                setPage(1);
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'library' && section.preset === 'pending')}
            >
              <span className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-violet-400" /> 待分类
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'library', preset: 'needs_review' });
                setPage(1);
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'library' && section.preset === 'needs_review')}
            >
              <span className="flex items-center gap-2">
                <HelpCircle className="h-4 w-4 text-amber-400" /> 待复核
              </span>
            </button>
          </div>
        </div>

        {/* 智能歌单 */}
        <div>
          <div className="mb-1.5 flex items-center justify-between px-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              智能歌单
            </span>
            <button
              onClick={() => {
                setSection({ type: 'smart', id: null });
                setMobileMenuOpen(false);
              }}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-emerald-300"
              title="管理或新建智能歌单"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="space-y-1">
            <button
              onClick={() => {
                setSection({ type: 'smart', id: null });
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'smart' && section.id === null)}
            >
              <span className="flex items-center gap-2">
                <Wand2 className="h-3.5 w-3.5 text-emerald-400" /> 全部智能歌单
              </span>
              <span className="text-[11px] text-slate-500">{smartPlaylists.length}</span>
            </button>
            {smartPlaylists.map((sp) => (
              <button
                key={sp.id}
                onClick={() => {
                  setSection({ type: 'smart', id: sp.id });
                  setMobileMenuOpen(false);
                }}
                className={navBtn(section.type === 'smart' && section.id === sp.id)}
              >
                <span className="truncate">{sp.name}</span>
                <span className="shrink-0 text-[11px] text-slate-500">{sp.matched_count}</span>
              </button>
            ))}
          </div>
        </div>

        {/* QQ 歌单 */}
        <div>
          <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            QQ 音乐歌单
          </div>
          <div className="space-y-1">
            {playlists
              .filter((p) => !p.is_liked_playlist && p.song_count > 0)
              .map((pl) => (
                <button
                  key={pl.dir_id}
                  onClick={() => {
                    setSection({ type: 'playlist', dirId: pl.dir_id, name: pl.name });
                    setPage(1);
                    setMobileMenuOpen(false);
                  }}
                  className={navBtn(section.type === 'playlist' && section.dirId === pl.dir_id)}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <ListMusic className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    <span className="truncate">{pl.name}</span>
                  </span>
                  <span className="shrink-0 text-[11px] text-slate-500">{pl.song_count}</span>
                </button>
              ))}
          </div>
        </div>

        {/* 管理工具 */}
        <div>
          <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            管理与设置
          </div>
          <div className="space-y-1">
            <button
              onClick={() => {
                setSection({ type: 'analytics' });
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'analytics')}
            >
              <span className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4" /> 数据分析
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'tags' });
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'tags')}
            >
              <span className="flex items-center gap-2">
                <Tags className="h-4 w-4" /> 标签管理
              </span>
            </button>
            <button
              onClick={() => {
                setSection({ type: 'settings' });
                setMobileMenuOpen(false);
              }}
              className={navBtn(section.type === 'settings')}
            >
              <span className="flex items-center gap-2">
                <Settings className="h-4 w-4" /> AI 与同步设置
              </span>
            </button>
          </div>
        </div>
      </div>

      <div className="border-t border-slate-800/80 px-4 py-3 text-[11px] text-slate-400">
        <div className="flex items-center gap-1.5 text-emerald-400">
          <ShieldCheck className="h-3.5 w-3.5" /> 原始「我喜欢」永久只读保护
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-950 pb-16 text-slate-100 lg:pb-0">
      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-slate-800/90 bg-slate-950/90 lg:block">
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile Sidebar Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 border-r border-slate-800 bg-slate-950 shadow-2xl">
            {sidebarContent}
          </div>
          <div className="flex-1 bg-black/60" onClick={() => setMobileMenuOpen(false)} />
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar */}
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-slate-950/85 px-4 py-3 backdrop-blur-md lg:px-6">
          <div className="flex flex-1 items-center gap-3">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800 lg:hidden"
              aria-label="打开菜单"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div className="relative max-w-md flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  if (section.type !== 'library' && section.type !== 'playlist') {
                    setSection({ type: 'library', preset: 'all' });
                  }
                }}
                placeholder="搜本地曲库（歌名、歌手、专辑）..."
                className="w-full rounded-xl border border-slate-800 bg-slate-900/90 py-2 pl-9 pr-8 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
              />
              {searchInput && (
                <button
                  onClick={() => setSearchInput('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-500 hover:text-slate-200"
                  title="清空搜索"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
            {searchInput.trim() && section.type !== 'search' && (
              <button
                onClick={() => {
                  setOnlineSearchSeed(searchInput.trim());
                  setSection({ type: 'search' });
                }}
                className="hidden shrink-0 items-center gap-1 rounded-xl border border-emerald-500/35 bg-emerald-500/15 px-3 py-2 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25 sm:inline-flex"
                title="在 QQ 音乐全网搜索该关键词并可直接收藏"
              >
                <Globe className="h-3.5 w-3.5" /> 去全网搜
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            {(section.type === 'library' || section.type === 'playlist') && (
              <select
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value);
                  setPage(1);
                }}
                className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              >
                <option value="liked_order">按喜欢顺序</option>
                <option value="recent">最近入库</option>
                <option value="year_desc">发行年份 ↓</option>
                <option value="year_asc">发行年份 ↑</option>
                <option value="rating_desc">偏好星级 ↓</option>
                <option value="title">歌名排序</option>
              </select>
            )}

            <button
              onClick={handleQuickSync}
              disabled={syncingQuick}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingQuick ? 'animate-spin' : ''}`} />
              {syncingQuick ? '同步中...' : '同步'}
            </button>
          </div>
        </header>

        {/* Page Body */}
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-6">
          {(section.type === 'library' || section.type === 'playlist') && (
            <LibraryView
              viewTitle={viewTitle}
              songs={songs}
              total={totalSongs}
              loading={loadingSongs}
              page={page}
              pageSize={pageSize}
              dimensions={dimensions}
              includeTags={includeTags}
              excludeTags={excludeTags}
              yearMin={yearMin}
              yearMax={yearMax}
              ratingMin={ratingMin}
              onToggleTag={handleToggleTag}
              onYearMinChange={(v) => {
                setYearMin(v);
                setPage(1);
              }}
              onYearMaxChange={(v) => {
                setYearMax(v);
                setPage(1);
              }}
              onRatingMinChange={(v) => {
                setRatingMin(v);
                setPage(1);
              }}
              onClearFilters={handleClearFilters}
              onPageChange={setPage}
              onSelectSong={setSelectedSong}
              onQuickRate={handleQuickRate}
              onCreateSmartPlaylistFromFilters={handleCreateSmartPlaylistFromFilters}
            />
          )}

          {section.type === 'search' && (
            <SearchView
              playlists={playlists}
              initialQuery={onlineSearchSeed}
              onClearInitialQuery={() => setOnlineSearchSeed('')}
              onLibraryChanged={() => {
                void loadMetadata();
                void loadSongs();
              }}
              onNotify={notify}
            />
          )}

          {section.type === 'smart' && (
            <SmartPlaylistsView
              dimensions={dimensions}
              smartPlaylists={smartPlaylists}
              activeId={section.id}
              draftSeed={smartDraftSeed}
              onClearDraftSeed={() => setSmartDraftSeed(null)}
              onSelectId={(id) => setSection({ type: 'smart', id })}
              onRefreshList={loadMetadata}
              onSelectSong={setSelectedSong}
              onNotify={notify}
            />
          )}

          {section.type === 'analytics' && (
            <AnalyticsView onJumpToFilter={handleJumpToFilter} />
          )}

          {section.type === 'tags' && (
            <TagManagerView
              dimensions={dimensions}
              onRefresh={loadMetadata}
              onNotify={notify}
            />
          )}

          {section.type === 'settings' && (
            <SettingsView
              onLibraryChanged={() => {
                void loadMetadata();
                void loadSongs();
              }}
              onNotify={notify}
            />
          )}
        </main>
      </div>

      {/* Mobile Bottom Navigation Bar (PWA friendly) */}
      <nav className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-slate-800 bg-slate-950/95 px-2 py-2 backdrop-blur-md lg:hidden">
        <button
          onClick={() => setSection({ type: 'library', preset: 'all' })}
          className={`flex flex-col items-center gap-0.5 text-[10px] ${
            section.type === 'library' || section.type === 'playlist'
              ? 'text-emerald-400'
              : 'text-slate-400'
          }`}
        >
          <Disc3 className="h-5 w-5" /> 曲库
        </button>
        <button
          onClick={() => setSection({ type: 'search' })}
          className={`flex flex-col items-center gap-0.5 text-[10px] ${
            section.type === 'search' ? 'text-emerald-400' : 'text-slate-400'
          }`}
        >
          <Globe className="h-5 w-5" /> 搜歌
        </button>
        <button
          onClick={() => setSection({ type: 'smart', id: null })}
          className={`flex flex-col items-center gap-0.5 text-[10px] ${
            section.type === 'smart' ? 'text-emerald-400' : 'text-slate-400'
          }`}
        >
          <Wand2 className="h-5 w-5" /> 智能歌单
        </button>
        <button
          onClick={() => setSection({ type: 'analytics' })}
          className={`flex flex-col items-center gap-0.5 text-[10px] ${
            section.type === 'analytics' ? 'text-emerald-400' : 'text-slate-400'
          }`}
        >
          <BarChart3 className="h-5 w-5" /> 分析
        </button>
        <button
          onClick={() => setSection({ type: 'settings' })}
          className={`flex flex-col items-center gap-0.5 text-[10px] ${
            section.type === 'settings' ? 'text-emerald-400' : 'text-slate-400'
          }`}
        >
          <Settings className="h-5 w-5" /> 设置
        </button>
      </nav>

      {/* Song Detail & Tag Editor Drawer */}
      <SongDrawer
        song={selectedSong}
        dimensions={dimensions}
        onClose={() => setSelectedSong(null)}
        onUpdated={handleSongUpdated}
        onNotify={notify}
      />

      {/* LAN PIN Unlock Modal */}
      {pinModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-2xl border border-slate-700 bg-slate-950 p-5 shadow-2xl">
            <h3 className="flex items-center gap-2 text-base font-semibold text-white">
              <Lock className="h-5 w-5 text-amber-400" /> 输入 MusicBox 访问口令
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              当前通过局域网访问，请输入电脑端设置的访问口令（PIN）。
            </p>
            <input
              type="password"
              value={pinPromptVal}
              onChange={(e) => setPinPromptVal(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void handleSubmitPin();
              }}
              placeholder="输入口令..."
              className="mt-3 w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
            />
            {pinErr && <div className="mt-2 text-xs text-rose-400">{pinErr}</div>}
            <button
              onClick={() => void handleSubmitPin()}
              className="mt-4 w-full rounded-xl bg-emerald-500 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
            >
              解锁进入
            </button>
          </div>
        </div>
      )}

      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed bottom-20 right-5 z-50 max-w-md rounded-xl border px-4 py-3 text-xs font-medium shadow-2xl lg:bottom-5 ${
            toast.tone === 'err'
              ? 'border-rose-500/40 bg-rose-950/95 text-rose-200'
              : 'border-emerald-500/40 bg-slate-900/95 text-emerald-200'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
