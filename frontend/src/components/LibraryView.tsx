import { useState } from 'react';
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ExternalLink,
  Filter,
  Heart,
  Lock,
  Plus,
  RotateCcw,
  Star,
} from 'lucide-react';
import type { Song, TagDimension } from '../types';
import { pickSongPlayUrl } from '../utils/playback';

interface Props {
  viewTitle: string;
  songs: Song[];
  total: number;
  loading: boolean;
  page: number;
  pageSize: number;
  dimensions: TagDimension[];
  includeTags: Record<string, string[]>;
  excludeTags: Record<string, string[]>;
  yearMin: string;
  yearMax: string;
  ratingMin: number | undefined;
  onToggleTag: (dimId: string, tagName: string, mode: 'include' | 'exclude') => void;
  onYearMinChange: (v: string) => void;
  onYearMaxChange: (v: string) => void;
  onRatingMinChange: (v: number | undefined) => void;
  onClearFilters: () => void;
  onPageChange: (page: number) => void;
  onSelectSong: (song: Song) => void;
  onQuickRate: (song: Song, rating: number) => void;
  onCreateSmartPlaylistFromFilters: () => void;
}

export function LibraryView({
  viewTitle,
  songs,
  total,
  loading,
  page,
  pageSize,
  dimensions,
  includeTags,
  excludeTags,
  yearMin,
  yearMax,
  ratingMin,
  onToggleTag,
  onYearMinChange,
  onYearMaxChange,
  onRatingMinChange,
  onClearFilters,
  onPageChange,
  onSelectSong,
  onQuickRate,
  onCreateSmartPlaylistFromFilters,
}: Props) {
  const [filterMode, setFilterMode] = useState<'include' | 'exclude'>('include');
  const [showAllDims, setShowAllDims] = useState(true);

  const activeFilterCount =
    Object.values(includeTags).reduce((s, a) => s + a.length, 0) +
    Object.values(excludeTags).reduce((s, a) => s + a.length, 0) +
    (yearMin ? 1 : 0) +
    (yearMax ? 1 : 0) +
    (ratingMin ? 1 : 0);

  const enabledDims = dimensions.filter((d) => d.is_visible && d.tags.length > 0);
  const visibleDims = showAllDims ? enabledDims : enabledDims.slice(0, 4);
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="space-y-4">
      {/* Multi-dimensional Filter Card */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Filter className="h-4 w-4 text-emerald-400" />
            <h2 className="text-sm font-semibold text-white">{viewTitle}</h2>
            <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
              已筛选 {total.toLocaleString()} 首
            </span>
            <button
              onClick={onCreateSmartPlaylistFromFilters}
              className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25"
              title="将当前筛选条件保存为智能歌单并支持同步到 QQ 音乐"
            >
              <Plus className="h-3 w-3" /> 创建智能歌单
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
              <button
                onClick={() => setFilterMode('include')}
                className={`rounded-md px-2.5 py-1 transition-colors ${
                  filterMode === 'include'
                    ? 'bg-emerald-500/20 text-emerald-300 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                包含模式
              </button>
              <button
                onClick={() => setFilterMode('exclude')}
                className={`rounded-md px-2.5 py-1 transition-colors ${
                  filterMode === 'exclude'
                    ? 'bg-rose-500/20 text-rose-300 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                排除模式
              </button>
            </div>

            {activeFilterCount > 0 && (
              <button
                onClick={onClearFilters}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-700"
              >
                <RotateCcw className="h-3 w-3" /> 清空 ({activeFilterCount})
              </button>
            )}

            <button
              onClick={() => setShowAllDims((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            >
              {showAllDims ? (
                <>
                  收起维度 <ChevronUp className="h-3.5 w-3.5" />
                </>
              ) : (
                <>
                  展开全部 <ChevronDown className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          </div>
        </div>

        {/* Dimension rows */}
        <div className="space-y-2">
          {visibleDims.map((dim) => {
            if (dim.tags.length === 0) return null;
            const incSet = new Set(includeTags[dim.id] ?? []);
            const excSet = new Set(excludeTags[dim.id] ?? []);

            return (
              <div key={dim.id} className="flex flex-col gap-1.5 sm:flex-row sm:items-start">
                <div className="w-16 shrink-0 pt-1 text-xs font-medium text-slate-400">
                  {dim.name}
                </div>
                <div className="flex flex-1 flex-wrap gap-1.5">
                  {dim.tags.map((tag) => {
                    const isInc = incSet.has(tag.name);
                    const isExc = excSet.has(tag.name);
                    return (
                      <button
                        key={tag.id}
                        onClick={() => onToggleTag(dim.id, tag.name, filterMode)}
                        onContextMenu={(e) => {
                          e.preventDefault();
                          onToggleTag(dim.id, tag.name, 'exclude');
                        }}
                        title="左键按当前模式筛选，右键快速排除"
                        className={`rounded-full px-2.5 py-0.5 text-xs transition-all ${
                          isInc
                            ? 'bg-emerald-500 text-slate-950 font-medium shadow-xs'
                            : isExc
                              ? 'border border-rose-500/50 bg-rose-500/15 text-rose-300 line-through'
                              : 'border border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-600 hover:text-white'
                        }`}
                      >
                        {isExc ? `排除 ${tag.name}` : tag.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}

          {/* Year Range + Rating quick row */}
          <div className="flex flex-wrap items-center gap-4 border-t border-slate-800/80 pt-2.5 text-xs">
            <div className="flex items-center gap-1.5">
              <span className="text-slate-400">发行年份</span>
              <input
                type="number"
                value={yearMin}
                onChange={(e) => onYearMinChange(e.target.value)}
                placeholder="如 2000"
                className="w-20 rounded-md border border-slate-700/80 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              />
              <span className="text-slate-500">—</span>
              <input
                type="number"
                value={yearMax}
                onChange={(e) => onYearMaxChange(e.target.value)}
                placeholder="如 2009"
                className="w-20 rounded-md border border-slate-700/80 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-slate-400">最低评分</span>
              {[3, 4, 5].map((star) => (
                <button
                  key={star}
                  onClick={() => onRatingMinChange(ratingMin === star ? undefined : star)}
                  className={`rounded-full px-2 py-0.5 transition-colors ${
                    ratingMin === star
                      ? 'bg-amber-400/20 text-amber-300 border border-amber-400/40'
                      : 'border border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  ★ {star}+
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Song List Table */}
      <div className="overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/50">
        {loading ? (
          <div className="py-16 text-center text-sm text-slate-400">正在加载曲库...</div>
        ) : songs.length === 0 ? (
          <div className="py-16 text-center text-sm text-slate-400">
            当前筛选条件下没有匹配歌曲，可以尝试放宽条件或清空筛选。
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-xs text-slate-400">
                <tr>
                  <th className="px-4 py-3 font-medium">歌曲 / 专辑</th>
                  <th className="px-3 py-3 font-medium">歌手</th>
                  <th className="px-3 py-3 font-medium">年份</th>
                  <th className="px-3 py-3 font-medium">多维标签</th>
                  <th className="px-3 py-3 font-medium">偏好</th>
                  <th className="px-3 py-3 text-right font-medium">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {songs.map((song) => {
                  const lockedSet = new Set(song.locked_dimensions);
                  return (
                    <tr
                      key={song.song_mid}
                      onClick={() => onSelectSong(song)}
                      className="cursor-pointer transition-colors hover:bg-slate-800/50"
                    >
                      <td className="max-w-xs px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="truncate font-medium text-slate-100">{song.title}</span>
                          {song.is_liked && (
                            <Heart className="h-3.5 w-3.5 shrink-0 fill-rose-500 text-rose-500" />
                          )}
                          {song.locked_dimensions.length > 0 && (
                            <span title={`已人工锁定 ${song.locked_dimensions.length} 个维度`}>
                              <Lock className="h-3 w-3 shrink-0 text-amber-400" />
                            </span>
                          )}
                        </div>
                        {song.album_name && (
                          <div className="mt-0.5 truncate text-xs text-slate-500">
                            {song.album_name}
                          </div>
                        )}
                      </td>

                      <td className="max-w-[160px] truncate px-3 py-3 text-slate-300">
                        {song.singer_names || '—'}
                      </td>

                      <td className="whitespace-nowrap px-3 py-3 text-xs text-slate-400">
                        {song.release_year ?? '—'}
                      </td>

                      <td className="px-3 py-3">
                        <div className="flex max-w-sm flex-wrap gap-1">
                          {song.tags.length === 0 ? (
                            <span className="text-xs text-slate-600">待分类</span>
                          ) : (
                            song.tags.slice(0, 6).map((t) => (
                              <span
                                key={`${t.dimension_id}-${t.tag_id}`}
                                className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] ${
                                  lockedSet.has(t.dimension_id)
                                    ? 'bg-amber-500/15 text-amber-300 border border-amber-500/25'
                                    : t.source === 'ai'
                                      ? 'bg-sky-500/15 text-sky-300'
                                      : 'bg-slate-800 text-slate-300'
                                }`}
                              >
                                {t.name}
                              </span>
                            ))
                          )}
                          {song.tags.length > 6 && (
                            <span className="text-[11px] text-slate-500">
                              +{song.tags.length - 6}
                            </span>
                          )}
                        </div>
                      </td>

                      <td
                        className="whitespace-nowrap px-3 py-3"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center gap-0.5">
                          {[1, 2, 3, 4, 5].map((star) => (
                            <button
                              key={star}
                              onClick={() => onQuickRate(song, star)}
                              className="p-0.5"
                              title={`${star} 星`}
                            >
                              <Star
                                className={`h-3.5 w-3.5 ${
                                  (song.rating ?? 0) >= star
                                    ? 'fill-amber-400 text-amber-400'
                                    : 'text-slate-700 hover:text-slate-500'
                                }`}
                              />
                            </button>
                          ))}
                        </div>
                      </td>

                      <td
                        className="whitespace-nowrap px-3 py-3 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <a
                          href={pickSongPlayUrl(song)}
                          target={pickSongPlayUrl(song).startsWith('http') ? 'musicbox_qq_player' : undefined}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-emerald-400 hover:bg-emerald-500/15"
                          title="手机端直连 qqmusic:// 协议唤起 App，电脑端复用同一个 QQ 音乐播放标签页"
                        >
                          播放 <ExternalLink className="h-3 w-3" />
                        </a>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {total > pageSize && (
          <div className="flex items-center justify-between border-t border-slate-800/80 px-4 py-3 text-xs text-slate-400">
            <span>
              第 {page} / {totalPages} 页 · 共 {total} 首
            </span>
            <div className="flex items-center gap-2">
              <button
                disabled={page <= 1}
                onClick={() => onPageChange(page - 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 hover:bg-slate-800 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> 上一页
              </button>
              <button
                disabled={page >= totalPages}
                onClick={() => onPageChange(page + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 hover:bg-slate-800 disabled:opacity-40"
              >
                下一页 <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
