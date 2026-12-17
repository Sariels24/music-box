import { useEffect, useState } from 'react';
import {
  ExternalLink,
  Heart,
  Lock,
  Sparkles,
  Star,
  Unlock,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { Song, TagDimension } from '../types';
import { pickSongPlayUrl } from '../utils/playback';

interface Props {
  song: Song | null;
  dimensions: TagDimension[];
  onClose: () => void;
  onUpdated: (song: Song) => void;
  onNotify: (msg: string, tone?: 'ok' | 'err') => void;
}

function formatDuration(sec: number | null): string {
  if (!sec || sec <= 0) return '--:--';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export function SongDrawer({ song, dimensions, onClose, onUpdated, onNotify }: Props) {
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);
  const [busyDim, setBusyDim] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [showHiddenDims, setShowHiddenDims] = useState(false);

  useEffect(() => {
    setNotes(song?.notes ?? '');
  }, [song?.song_mid, song?.notes]);

  if (!song) return null;

  const lockedSet = new Set(song.locked_dimensions);
  const selectedByDim = new Map<string, number[]>();
  for (const st of song.tags) {
    const arr = selectedByDim.get(st.dimension_id) ?? [];
    arr.push(st.tag_id);
    selectedByDim.set(st.dimension_id, arr);
  }

  const handleToggleTag = async (dim: TagDimension, tagId: number) => {
    setBusyDim(dim.id);
    try {
      const current = selectedByDim.get(dim.id) ?? [];
      let next: number[];
      if (dim.is_multi_select) {
        next = current.includes(tagId)
          ? current.filter((id) => id !== tagId)
          : [...current, tagId];
      } else {
        next = current.includes(tagId) ? [] : [tagId];
      }
      const updated = await api.setSongDimensionTags(song.song_mid, dim.id, next, true);
      onUpdated(updated);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '更新标签失败', 'err');
    } finally {
      setBusyDim(null);
    }
  };

  const handleToggleLock = async (dimId: string) => {
    setBusyDim(dimId);
    try {
      const updated = lockedSet.has(dimId)
        ? await api.unlockSongDimension(song.song_mid, dimId)
        : await api.lockSongDimension(song.song_mid, dimId);
      onUpdated(updated);
      onNotify(lockedSet.has(dimId) ? '已解锁该维度（AI 可重新分类）' : '已锁定该维度（AI 不会覆盖）');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '切换锁定失败', 'err');
    } finally {
      setBusyDim(null);
    }
  };

  const handleSetRating = async (star: number) => {
    try {
      const updated =
        song.rating === star
          ? await api.patchSong(song.song_mid, { clear_rating: true })
          : await api.patchSong(song.song_mid, { rating: star });
      onUpdated(updated);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '保存评分失败', 'err');
    }
  };

  const handleSaveNotes = async () => {
    setSavingNotes(true);
    try {
      const updated = await api.patchSong(song.song_mid, { notes });
      onUpdated(updated);
      onNotify('备注已保存');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '保存备注失败', 'err');
    } finally {
      setSavingNotes(false);
    }
  };

  const handleAITagSingle = async () => {
    setAiBusy(true);
    try {
      await api.startAITagging({ scope: 'song_mids', song_mids: [song.song_mid] });
      onNotify('已触发单曲 AI 分类，稍后自动刷新结果');
      // Poll briefly until completed
      for (let i = 0; i < 20; i++) {
        await new Promise((r) => setTimeout(r, 1200));
        const st = await api.getAITaggingStatus();
        if (st.status !== 'running') {
          const fresh = await api.getSong(song.song_mid);
          onUpdated(fresh);
          if (st.status === 'failed' || st.failed > 0) {
            onNotify(st.error || '单曲 AI 分类未完成，请检查模型配置', 'err');
          } else {
            onNotify('单曲 AI 分类完成（已自动跳过锁定维度）');
          }
          break;
        }
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '触发 AI 分类失败', 'err');
    } finally {
      setAiBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/55 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-slate-800 bg-slate-950 shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-800/90 px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-lg font-semibold text-white">{song.title}</h2>
              {song.is_liked && <Heart className="h-4 w-4 shrink-0 fill-rose-500 text-rose-500" />}
            </div>
            <p className="mt-0.5 truncate text-sm text-slate-400">
              {song.singer_names || '未知歌手'} · {song.album_name || '未知专辑'}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span className="rounded bg-slate-900 px-2 py-0.5 border border-slate-800">
                年份：{song.release_year ?? '待补全'}
              </span>
              <span className="rounded bg-slate-900 px-2 py-0.5 border border-slate-800">
                时长：{formatDuration(song.duration_sec)}
              </span>
              <a
                href={pickSongPlayUrl(song)}
                target={pickSongPlayUrl(song).startsWith('http') ? 'musicbox_qq_player' : undefined}
                className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300 hover:bg-emerald-500/25"
              >
                QQ 音乐打开 <ExternalLink className="h-3 w-3" />
              </a>
              <a
                href={song.h5_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 text-slate-300 hover:bg-slate-700"
                title="备用 H5 链接（若手机浏览器拦截协议跳转可使用）"
              >
                H5 备用 <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            aria-label="关闭"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {/* Rating + AI Trigger */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <div>
              <div className="text-xs font-medium text-slate-400">偏好评分</div>
              <div className="mt-1 flex items-center gap-1">
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    key={star}
                    onClick={() => handleSetRating(star)}
                    className="p-0.5 transition-transform hover:scale-110"
                    title={`${star} 星（再次点击取消）`}
                  >
                    <Star
                      className={`h-5 w-5 ${
                        (song.rating ?? 0) >= star
                          ? 'fill-amber-400 text-amber-400'
                          : 'text-slate-600 hover:text-slate-400'
                      }`}
                    />
                  </button>
                ))}
              </div>
            </div>

            <button
              onClick={handleAITagSingle}
              disabled={aiBusy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {aiBusy ? 'AI 分析中...' : 'AI 分类此曲'}
            </button>
          </div>

          {/* AI status info */}
          {(song.ai_reason || song.ai_confidence !== null) && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3 text-xs text-slate-300">
              <div className="flex items-center justify-between text-slate-400">
                <span>AI 分类状态：{song.ai_status}</span>
                {song.ai_confidence !== null && (
                  <span>置信度：{Math.round(song.ai_confidence * 100)}%</span>
                )}
              </div>
              {song.ai_reason && <p className="mt-1.5 text-slate-200">{song.ai_reason}</p>}
            </div>
          )}

          {/* Multi-dimensional tag editor */}
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                多维标签（人工修改后自动锁定 🔒）
              </h3>
            </div>

            {dimensions
              .filter((d) => d.is_visible || showHiddenDims)
              .map((dim) => {
              const selected = new Set(selectedByDim.get(dim.id) ?? []);
              const isLocked = lockedSet.has(dim.id);
              const isBusy = busyDim === dim.id;

              return (
                <div
                  key={dim.id}
                  className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3.5"
                >
                  <div className="mb-2.5 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-slate-200">{dim.name}</span>
                      <span className="text-[11px] text-slate-500">
                        {dim.is_multi_select ? '多选' : '单选'}
                      </span>
                    </div>
                    <button
                      onClick={() => handleToggleLock(dim.id)}
                      disabled={isBusy}
                      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] transition-colors ${
                        isLocked
                          ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25'
                          : 'bg-slate-800 text-slate-400 hover:text-slate-200'
                      }`}
                      title={isLocked ? '点击解锁，允许 AI 重新覆盖该维度' : '点击锁定，防止 AI 覆盖'}
                    >
                      {isLocked ? (
                        <>
                          <Lock className="h-3 w-3" /> 已锁定
                        </>
                      ) : (
                        <>
                          <Unlock className="h-3 w-3" /> 未锁定
                        </>
                      )}
                    </button>
                  </div>

                  {dim.tags.length === 0 ? (
                    <p className="text-xs text-slate-500">暂无标签，可在「标签管理」中添加</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {dim.tags.map((tag) => {
                        const active = selected.has(tag.id);
                        return (
                          <button
                            key={tag.id}
                            disabled={isBusy}
                            onClick={() => handleToggleTag(dim, tag.id)}
                            className={`rounded-full px-2.5 py-1 text-xs transition-all ${
                              active
                                ? 'bg-emerald-500 text-slate-950 font-medium shadow-sm'
                                : 'border border-slate-700/80 bg-slate-900 text-slate-300 hover:border-slate-500 hover:text-white'
                            }`}
                          >
                            {tag.name}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}

            {dimensions.some((d) => !d.is_visible) && (
              <button
                onClick={() => setShowHiddenDims((v) => !v)}
                className="w-full rounded-xl border border-dashed border-slate-800 py-2 text-xs text-slate-400 hover:border-slate-700 hover:text-slate-200"
              >
                {showHiddenDims
                  ? '收起已隐藏维度'
                  : `展开已隐藏维度（${dimensions
                      .filter((d) => !d.is_visible)
                      .map((d) => d.name)
                      .join(' / ')}）`}
              </button>
            )}
          </div>

          {/* Notes */}
          <div className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3.5">
            <label className="text-xs font-medium text-slate-400">个人笔记 / 听歌记忆</label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={3}
              placeholder="记录这首歌的回忆、推荐场景..."
              className="mt-2 w-full rounded-lg border border-slate-700/80 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
            <div className="mt-2 flex justify-end">
              <button
                onClick={handleSaveNotes}
                disabled={savingNotes}
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
              >
                {savingNotes ? '保存中...' : '保存笔记'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
