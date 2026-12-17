import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Disc3,
  Heart,
  Lock,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api/client';
import type { AnalyticsDetails } from '../types';

interface Props {
  onJumpToFilter: (dimId: string, tagName: string) => void;
}

export function AnalyticsView({ onJumpToFilter }: Props) {
  const [data, setData] = useState<AnalyticsDetails | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.analyticsDetails();
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading || !data) {
    return <div className="py-16 text-center text-sm text-slate-400">正在统计曲库数据...</div>;
  }

  const { overview, ai_status_counts, locked_songs_count, distributions, top_singers, playlists } =
    data;
  const taggedCount = (ai_status_counts.tagged ?? 0) + (ai_status_counts.needs_review ?? 0);

  const kpis = [
    { label: '本地总曲库', value: overview.total_songs, icon: Disc3, tone: 'text-emerald-400' },
    { label: '我喜欢', value: overview.liked_songs, icon: Heart, tone: 'text-rose-400' },
    { label: '已补全年份', value: overview.enriched_songs, icon: CheckCircle2, tone: 'text-sky-400' },
    { label: 'AI 已分类', value: taggedCount, icon: BarChart3, tone: 'text-violet-400' },
    { label: '人工锁定曲目', value: locked_songs_count, icon: Lock, tone: 'text-amber-400' },
    {
      label: '未归档红心',
      value: overview.unorganized_liked_songs,
      icon: AlertTriangle,
      tone: 'text-orange-400',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            <BarChart3 className="h-5 w-5 text-emerald-400" /> 曲库数据分析与体检
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            点击任意标签分布条可直接跳转筛选对应歌曲。
          </p>
        </div>
        <button
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" /> 刷新统计
        </button>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.label}
              className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400">{item.label}</span>
                <Icon className={`h-4 w-4 ${item.tone}`} />
              </div>
              <div className="mt-2 text-2xl font-bold text-white">
                {item.value.toLocaleString()}
              </div>
            </div>
          );
        })}
      </div>

      {/* Dimension distributions */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {distributions
          .filter((d) => d.items.length > 0)
          .map((dist) => {
            const maxVal = Math.max(1, ...dist.items.map((x) => x.count));
            return (
              <div
                key={dist.dimension_id}
                className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4"
              >
                <h3 className="mb-3 text-sm font-semibold text-white">
                  {dist.dimension_name}分布
                </h3>
                <div className="space-y-2">
                  {dist.items.slice(0, 10).map((row) => (
                    <button
                      key={row.name}
                      onClick={() => onJumpToFilter(dist.dimension_id, row.name)}
                      className="group flex w-full items-center gap-3 text-left text-xs"
                    >
                      <span className="w-16 shrink-0 truncate text-slate-300 group-hover:text-emerald-300">
                        {row.name}
                      </span>
                      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all group-hover:brightness-110"
                          style={{ width: `${Math.max(4, (row.count / maxVal) * 100)}%` }}
                        />
                      </div>
                      <span className="w-10 shrink-0 text-right text-slate-400">{row.count}</span>
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
      </div>

      {/* Top singers + Duplicate health check */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">收藏最多歌手 Top 15</h3>
          <div className="space-y-2">
            {top_singers.map((s, idx) => (
              <div key={s.name} className="flex items-center justify-between text-xs">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="w-5 text-slate-500">{idx + 1}.</span>
                  <span className="truncate text-slate-200">{s.name}</span>
                </div>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                  {s.count} 首
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4">
            <h3 className="mb-2 text-sm font-semibold text-white">
              曲库体检：同歌名同歌手不同版本（共 {overview.duplicate_title_groups} 组）
            </h3>
            {overview.duplicate_samples.length === 0 ? (
              <p className="text-xs text-slate-400">未发现重复歌名组。</p>
            ) : (
              <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1 text-xs">
                {overview.duplicate_samples.map((dup) => (
                  <div
                    key={`${dup.title}-${dup.singer_names}`}
                    className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-1.5"
                  >
                    <div className="min-w-0 truncate">
                      <span className="font-medium text-slate-200">{dup.title}</span>
                      <span className="ml-2 text-slate-500">{dup.singer_names}</span>
                    </div>
                    <span className="ml-2 shrink-0 rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-300">
                      {dup.count} 版本
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4">
            <h3 className="mb-2 text-sm font-semibold text-white">已同步 QQ 歌单概览</h3>
            <div className="flex flex-wrap gap-2">
              {playlists.map((pl) => (
                <span
                  key={pl.dir_id}
                  className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-300"
                >
                  {pl.name} <span className="text-slate-500">({pl.song_count})</span>
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
