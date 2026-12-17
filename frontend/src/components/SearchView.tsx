import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Globe,
  Heart,
  Plus,
  Search,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { Playlist, QQSearchSong } from '../types';
import { pickSongPlayUrl } from '../utils/playback';

interface Props {
  playlists: Playlist[];
  initialQuery?: string;
  onClearInitialQuery?: () => void;
  onLibraryChanged: () => void;
  onNotify: (msg: string, tone?: 'ok' | 'err') => void;
}

function formatSec(sec: number): string {
  if (!sec || sec <= 0) return '--:--';
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
}

export function SearchView({
  playlists,
  initialQuery,
  onClearInitialQuery,
  onLibraryChanged,
  onNotify,
}: Props) {
  const writablePlaylists = playlists.filter((p) => !p.is_liked_playlist && p.tid !== null);

  const [query, setQuery] = useState('');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [items, setItems] = useState<QQSearchSong[]>([]);
  const [loading, setLoading] = useState(false);

  // Target playlist selector for one-click collect
  const [targetDirId, setTargetDirId] = useState<string>(
    writablePlaylists[0]?.dir_id ?? 'local_only'
  );
  const [writeEnabled, setWriteEnabled] = useState<boolean | null>(null);
  const [probing, setProbing] = useState(false);
  const [collectingMid, setCollectingMid] = useState<string | null>(null);
  const [collectedMids, setCollectedMids] = useState<Record<string, string>>({});

  // Lyrics preview modal
  const [lyricModal, setLyricModal] = useState<{ title: string; text: string; loading: boolean } | null>(
    null
  );

  useEffect(() => {
    api
      .getWritebackStatus()
      .then((st) => setWriteEnabled(st.write_enabled))
      .catch(() => setWriteEnabled(false));
  }, []);

  useEffect(() => {
    if (targetDirId === 'local_only' && writablePlaylists.length > 0) {
      // Keep user's explicit selection if already chosen; only initialize once if list loaded late
    } else if (
      targetDirId !== 'local_only' &&
      writablePlaylists.length > 0 &&
      !writablePlaylists.some((p) => p.dir_id === targetDirId)
    ) {
      setTargetDirId(writablePlaylists[0].dir_id);
    }
  }, [writablePlaylists, targetDirId]);

  const executeSearch = async (q: string, targetPage = 1) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    setLoading(true);
    setSubmittedQuery(trimmed);
    setPage(targetPage);
    try {
      const res = await api.searchQQMusic(trimmed, targetPage, 20);
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'QQ 音乐搜索失败', 'err');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (initialQuery && initialQuery.trim()) {
      setQuery(initialQuery.trim());
      void executeSearch(initialQuery.trim(), 1);
      onClearInitialQuery?.();
    }
  }, [initialQuery]);

  const handleRunProbe = async () => {
    setProbing(true);
    try {
      await api.runWritebackProbe();
      setWriteEnabled(true);
      onNotify('写前探针通过！现在可以直接一键收藏歌曲到自建 QQ 歌单');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '写前探针失败', 'err');
    } finally {
      setProbing(false);
    }
  };

  const handleCollect = async (song: QQSearchSong) => {
    setCollectingMid(song.mid);
    try {
      const res = await api.collectQQSong(song, targetDirId);
      setCollectedMids((prev) => ({ ...prev, [song.mid]: res.target_playlist_name }));
      setItems((prev) => prev.map((it) => (it.mid === song.mid ? { ...it, in_library: true } : it)));
      onLibraryChanged();
      onNotify(
        res.added_to_qq
          ? `已收藏「${res.title}」到 QQ 音乐歌单「${res.target_playlist_name}」并同步入本地曲库！`
          : `已将「${res.title}」收录到本地曲库并自动补全元数据！`
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '收藏失败', 'err');
    } finally {
      setCollectingMid(null);
    }
  };

  const handleOpenLyrics = async (song: QQSearchSong) => {
    setLyricModal({ title: `${song.name} — ${song.singer_names}`, text: '', loading: true });
    try {
      const res = await api.getQQLyrics(song.mid);
      setLyricModal({
        title: `${song.name} — ${song.singer_names}`,
        text: res.lyric || '暂无歌词',
        loading: false,
      });
    } catch (err) {
      setLyricModal({
        title: `${song.name} — ${song.singer_names}`,
        text: err instanceof Error ? err.message : '获取歌词失败',
        loading: false,
      });
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / 20));

  return (
    <div className="space-y-5">
      {/* Header */}
      <div>
        <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
          <Globe className="h-5 w-5 text-emerald-400" /> QQ 音乐全网搜歌与一键收藏
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          直接按歌名、歌手或专辑搜索 QQ 音乐全网曲库，查看歌词、试听，并一键收藏到你的自建 QQ 歌单（自动补齐年代/语种/地区/流派并入库）。
        </p>
      </div>

      {/* Search + Collect Target Bar */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 space-y-3">
        <div className="flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void executeSearch(query, 1);
              }}
              placeholder="输入歌名、歌手或专辑名，按回车搜索 QQ 音乐全网..."
              className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pl-9 pr-9 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
            {query && (
              <button
                onClick={() => setQuery('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-500 hover:text-slate-200"
                title="清空输入"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <button
            onClick={() => void executeSearch(query, 1)}
            disabled={loading || !query.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-500 px-5 py-2.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            <Search className="h-4 w-4" />
            {loading ? '搜索中...' : '全网搜索'}
          </button>
        </div>

        {/* Collect Target Selector + Probe Gate */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-slate-400">一键收藏目标：</span>
            <select
              value={targetDirId}
              onChange={(e) => setTargetDirId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
            >
              {writablePlaylists.length > 0 && (
                <optgroup label="直接写入我的 QQ 自建歌单（同步后客户端可播）">
                  {writablePlaylists.map((pl) => (
                    <option key={pl.dir_id} value={pl.dir_id}>
                      QQ 歌单：{pl.name} ({pl.song_count} 首)
                    </option>
                  ))}
                </optgroup>
              )}
              <optgroup label="仅本地保存">
                <option value="local_only">仅收录到本地 MusicBox 曲库（不写入云端）</option>
              </optgroup>
            </select>
            <span className="text-[11px] text-slate-500">
              （注：受安全边界保护，不能直接写入「我喜欢」，请选择任意自建歌单）
            </span>
          </div>

          {targetDirId !== 'local_only' && writeEnabled === false && (
            <button
              onClick={() => void handleRunProbe()}
              disabled={probing}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              {probing ? '探针检测中...' : '首次收藏需先点此运行写前探针'}
            </button>
          )}
          {targetDirId !== 'local_only' && writeEnabled === true && (
            <span className="inline-flex items-center gap-1 text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" /> 写入通道已就绪
            </span>
          )}
        </div>
      </div>

      {/* Results List */}
      <div className="overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/50">
        {loading ? (
          <div className="py-16 text-center text-sm text-slate-400">正在搜索 QQ 音乐...</div>
        ) : !submittedQuery ? (
          <div className="py-16 text-center text-sm text-slate-500">
            在上方输入歌名、歌手或专辑名即可搜索 QQ 音乐全网歌曲并直接收藏。
          </div>
        ) : items.length === 0 ? (
          <div className="py-16 text-center text-sm text-slate-400">
            没有搜到与「{submittedQuery}」匹配的歌曲。
          </div>
        ) : (
          <div className="divide-y divide-slate-800/60">
            <div className="flex items-center justify-between bg-slate-950/60 px-4 py-2.5 text-xs text-slate-400">
              <span>
                搜索「<strong className="text-slate-200">{submittedQuery}</strong>」共找到约{' '}
                {total.toLocaleString()} 首
              </span>
              <span>第 {page} 页</span>
            </div>

            {items.map((song) => {
              const playUrl = pickSongPlayUrl({
                song_mid: song.mid,
                song_id: song.song_id ? String(song.song_id) : null,
                h5_url: song.h5_url,
                desktop_url: song.desktop_url,
              });
              const justCollectedTo = collectedMids[song.mid];
              const isBusy = collectingMid === song.mid;

              return (
                <div
                  key={song.mid}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-slate-800/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium text-slate-100">
                        {song.name}
                      </span>
                      {song.is_liked && (
                        <Heart className="h-3.5 w-3.5 shrink-0 fill-rose-500 text-rose-500" />
                      )}
                      {song.in_library && (
                        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-300 border border-emerald-500/30">
                          已在本地曲库
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-xs text-slate-400">
                      {song.singer_names || '未知歌手'}
                      {song.album ? ` · 《${song.album}》` : ''}
                      {' · '}
                      {formatSec(song.duration_seconds)}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    <button
                      onClick={() => void handleOpenLyrics(song)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                      title="查看歌词"
                    >
                      <FileText className="h-3.5 w-3.5" /> 歌词
                    </button>

                    <a
                      href={playUrl}
                      target={playUrl.startsWith('http') ? 'musicbox_qq_player' : undefined}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-emerald-400 hover:bg-slate-800"
                    >
                      播放 <ExternalLink className="h-3 w-3" />
                    </a>

                    <button
                      onClick={() => void handleCollect(song)}
                      disabled={isBusy}
                      className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
                        justCollectedTo
                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/35'
                          : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                      }`}
                    >
                      {justCollectedTo ? (
                        <>
                          <Check className="h-3.5 w-3.5" /> 已收藏
                        </>
                      ) : (
                        <>
                          <Plus className="h-3.5 w-3.5" /> {isBusy ? '收藏中...' : '收藏'}
                        </>
                      )}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Pagination */}
        {items.length > 0 && total > 20 && (
          <div className="flex items-center justify-between border-t border-slate-800/80 px-4 py-3 text-xs text-slate-400">
            <span>
              第 {page} / {totalPages} 页
            </span>
            <div className="flex items-center gap-2">
              <button
                disabled={page <= 1 || loading}
                onClick={() => void executeSearch(submittedQuery, page - 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 hover:bg-slate-800 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> 上一页
              </button>
              <button
                disabled={page >= totalPages || loading}
                onClick={() => void executeSearch(submittedQuery, page + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 hover:bg-slate-800 disabled:opacity-40"
              >
                下一页 <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Lyrics Modal */}
      {lyricModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs">
          <div className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-2xl border border-slate-700 bg-slate-950 p-5 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="truncate text-sm font-semibold text-white">{lyricModal.title}</h3>
              <button
                onClick={() => setLyricModal(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-3 flex-1 overflow-y-auto whitespace-pre-wrap text-xs leading-6 text-slate-300">
              {lyricModal.loading ? '正在加载歌词...' : lyricModal.text}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
