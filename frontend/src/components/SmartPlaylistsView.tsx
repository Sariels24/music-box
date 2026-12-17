import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CloudUpload,
  ExternalLink,
  Pencil,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  SmartPlaylist,
  SmartPlaylistDetail,
  SmartRule,
  Song,
  TagDimension,
  WritebackPreview,
} from '../types';
import { pickPlaylistPlayUrl, pickSongPlayUrl } from '../utils/playback';

interface DraftSeed {
  name: string;
  match_mode: 'ALL' | 'ANY';
  rules: SmartRule[];
}

interface Props {
  dimensions: TagDimension[];
  smartPlaylists: SmartPlaylist[];
  activeId: number | null;
  draftSeed: DraftSeed | null;
  onClearDraftSeed: () => void;
  onSelectId: (id: number | null) => void;
  onRefreshList: () => Promise<void>;
  onSelectSong: (song: Song) => void;
  onNotify: (msg: string, tone?: 'ok' | 'err') => void;
}

function summarizeRule(rule: SmartRule, dimensions: TagDimension[]): string {
  const opLabels: Record<string, string> = {
    in: '包含',
    all_in: '同时包含',
    not_in: '排除',
    between: '介于',
    gte: '≥',
    lte: '≤',
    contains: '包含',
    not_contains: '排除',
    eq: '等于',
  };
  const opText = opLabels[rule.op] || rule.op;
  if (rule.field.startsWith('tag:')) {
    const dimId = rule.field.slice(4);
    const dim = dimensions.find((d) => d.id === dimId);
    const val = Array.isArray(rule.value) ? rule.value.join('、') : String(rule.value ?? '');
    return `${dim?.name || dimId} ${opText} ${val}`;
  }
  if (rule.field === 'year') {
    const val = Array.isArray(rule.value)
      ? `${rule.value[0] || '...'} — ${rule.value[1] || '...'}`
      : String(rule.value ?? '');
    return `发行年份 ${opText} ${val}`;
  }
  if (rule.field === 'singer') return `歌手 ${opText}「${rule.value}」`;
  if (rule.field === 'title') return `歌名 ${opText}「${rule.value}」`;
  if (rule.field === 'album') return `专辑 ${opText}「${rule.value}」`;
  if (rule.field === 'rating') return `偏好评分 ${opText} ${rule.value} 星`;
  if (rule.field === 'is_liked') return rule.value ? '仅限「我喜欢」' : '非「我喜欢」';
  return `${rule.field} ${opText} ${JSON.stringify(rule.value)}`;
}

export function SmartPlaylistsView({
  dimensions,
  smartPlaylists,
  activeId,
  draftSeed,
  onClearDraftSeed,
  onSelectId,
  onRefreshList,
  onSelectSong,
  onNotify,
}: Props) {
  const [detail, setDetail] = useState<SmartPlaylistDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  // Builder state
  const [editing, setEditing] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [matchMode, setMatchMode] = useState<'ALL' | 'ANY'>('ALL');
  const [rules, setRules] = useState<SmartRule[]>([]);
  const [autoIncludeNew, setAutoIncludeNew] = useState(true);
  const [syncToQQ, setSyncToQQ] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rulePreview, setRulePreview] = useState<{ total: number; items: Song[] } | null>(null);

  // Writeback modal state
  const [wbOpen, setWbOpen] = useState(false);
  const [wbTarget, setWbTarget] = useState<SmartPlaylist | null>(null);
  const [wbRemoveExtra, setWbRemoveExtra] = useState(false);
  const [wbPreview, setWbPreview] = useState<WritebackPreview | null>(null);
  const [wbLoading, setWbLoading] = useState(false);
  const [wbProbing, setWbProbing] = useState(false);
  const [wbApplying, setWbApplying] = useState(false);

  // Open pre-filled builder when user clicked "+ 创建智能歌单" from LibraryView
  useEffect(() => {
    if (!draftSeed) return;
    setEditing(true);
    setEditingId(null);
    setName(draftSeed.name);
    setDescription('');
    setMatchMode(draftSeed.match_mode);
    setRules(draftSeed.rules.length > 0 ? draftSeed.rules : [{ field: 'tag:decade', op: 'in', value: ['00s'] }]);
    setAutoIncludeNew(true);
    setSyncToQQ(false);
    onClearDraftSeed();
  }, [draftSeed, onClearDraftSeed]);

  // Load selected smart playlist detail
  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    api
      .getSmartPlaylist(activeId, 150)
      .then((res) => setDetail(res))
      .catch((err) => onNotify(err instanceof Error ? err.message : '加载智能歌单失败', 'err'))
      .finally(() => setLoadingDetail(false));
  }, [activeId, smartPlaylists, onNotify]);

  // Live rule match preview while editing
  useEffect(() => {
    if (!editing) return;
    const timer = window.setTimeout(() => {
      api
        .previewSmartRules(matchMode, rules, 12)
        .then((res) => setRulePreview(res))
        .catch(() => {});
    }, 280);
    return () => window.clearTimeout(timer);
  }, [editing, matchMode, rules]);

  const startCreate = () => {
    setEditing(true);
    setEditingId(null);
    setName('');
    setDescription('');
    setMatchMode('ALL');
    setRules([
      { field: 'tag:language', op: 'in', value: ['国语'] },
      { field: 'tag:version', op: 'not_in', value: ['Live', '伴奏'] },
    ]);
    setAutoIncludeNew(true);
    setSyncToQQ(false);
  };

  const startEdit = (sp: SmartPlaylist) => {
    setEditing(true);
    setEditingId(sp.id);
    setName(sp.name);
    setDescription(sp.description || '');
    setMatchMode(sp.match_mode);
    setRules(sp.rules.length > 0 ? sp.rules : []);
    setAutoIncludeNew(sp.auto_include_new);
    setSyncToQQ(sp.sync_to_qq);
  };

  const handleSave = async () => {
    if (!name.trim()) {
      onNotify('请填写智能歌单名称', 'err');
      return;
    }
    setSaving(true);
    try {
      const payload = {
        name: name.trim(),
        description: description.trim() || undefined,
        match_mode: matchMode,
        rules,
        auto_include_new: autoIncludeNew,
        sync_to_qq: syncToQQ,
      };
      const saved = editingId
        ? await api.updateSmartPlaylist(editingId, payload)
        : await api.createSmartPlaylist(payload);
      await onRefreshList();
      onSelectId(saved.id);
      setEditing(false);
      onNotify(editingId ? `已更新智能歌单「${saved.name}」` : `已创建智能歌单「${saved.name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '保存智能歌单失败', 'err');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (sp: SmartPlaylist) => {
    if (!window.confirm(`确定删除本地智能歌单「${sp.name}」吗？（不会删除 QQ 音乐里的云端歌单）`)) return;
    try {
      await api.deleteSmartPlaylist(sp.id);
      if (activeId === sp.id) onSelectId(null);
      await onRefreshList();
      onNotify(`已删除本地智能歌单「${sp.name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  const addRuleRow = () => {
    setRules((prev) => [...prev, { field: 'tag:genre', op: 'in', value: [] }]);
  };

  const updateRuleRow = (idx: number, patch: Partial<SmartRule>) => {
    setRules((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const removeRuleRow = (idx: number) => {
    setRules((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleFieldChange = (idx: number, newField: string) => {
    if (newField.startsWith('tag:')) {
      updateRuleRow(idx, { field: newField, op: 'in', value: [] });
    } else if (newField === 'year') {
      updateRuleRow(idx, { field: 'year', op: 'between', value: [2000, 2009] });
    } else if (newField === 'rating') {
      updateRuleRow(idx, { field: 'rating', op: 'gte', value: 4 });
    } else if (newField === 'is_liked') {
      updateRuleRow(idx, { field: 'is_liked', op: 'eq', value: true });
    } else {
      updateRuleRow(idx, { field: newField, op: 'contains', value: '' });
    }
  };

  // Writeback flow
  const openWritebackModal = async (sp: SmartPlaylist, removeExtra = false) => {
    setWbTarget(sp);
    setWbRemoveExtra(removeExtra);
    setWbOpen(true);
    setWbPreview(null);
    setWbLoading(true);
    try {
      const prev = await api.previewSmartSync(sp.id, removeExtra);
      setWbPreview(prev);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '预览同步差异失败', 'err');
    } finally {
      setWbLoading(false);
    }
  };

  const handleRunProbe = async () => {
    setWbProbing(true);
    try {
      await api.runWritebackProbe();
      onNotify('写前探针通过！已解锁受控歌单回写能力');
      if (wbTarget) {
        const prev = await api.previewSmartSync(wbTarget.id, wbRemoveExtra);
        setWbPreview(prev);
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '写前探针失败', 'err');
    } finally {
      setWbProbing(false);
    }
  };

  const handleApplyWriteback = async () => {
    if (!wbTarget || !wbPreview) return;
    setWbApplying(true);
    try {
      const res = await api.applySmartSync(wbTarget.id, wbPreview.preview_hash, wbRemoveExtra);
      onNotify(
        `同步成功！已向 QQ 音乐「${res.name}」新增 ${res.added} 首${res.removed ? `，移除 ${res.removed} 首` : ''}。现在可以直接在 QQ 音乐客户端连续播放！`
      );
      setWbOpen(false);
      await onRefreshList();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '同步写入失败', 'err');
    } finally {
      setWbApplying(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            <Wand2 className="h-5 w-5 text-emerald-400" /> 智能歌单与 QQ 音乐同步
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            按规则自动筛选歌曲并同步到 QQ 音乐生成真实歌单，直接在电脑/手机 QQ 音乐客户端 AFK 连续播放，且永不改动「我喜欢」。
          </p>
        </div>

        <button
          onClick={startCreate}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
        >
          <Plus className="h-4 w-4" /> 新建智能歌单
        </button>
      </div>

      {/* Rule Builder Panel */}
      {editing && (
        <div className="rounded-2xl border border-emerald-500/35 bg-slate-900/80 p-5 shadow-xl">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-emerald-300">
              {editingId ? '编辑智能歌单规则' : '创建新智能歌单'}
            </h3>
            <button
              onClick={() => setEditing(false)}
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <label className="text-xs text-slate-400">歌单名称（同步到 QQ 音乐时将使用此名称）</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="例如：千禧年华语 R&B、日系摇滚精选"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="text-xs text-slate-400">备注说明（可选）</label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="例如：开车/深夜循环歌单"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="text-slate-400">匹配方式：</span>
              <select
                value={matchMode}
                onChange={(e) => setMatchMode(e.target.value as 'ALL' | 'ANY')}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-200"
              >
                <option value="ALL">满足以下全部条件 (AND)</option>
                <option value="ANY">满足以下任一条件 (OR)</option>
              </select>
            </div>
            <button
              onClick={addRuleRow}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
            >
              <Plus className="h-3.5 w-3.5" /> 添加条件
            </button>
          </div>

          {/* Dynamic rule rows */}
          <div className="mt-3 space-y-2.5">
            {rules.map((rule, idx) => {
              const isTag = rule.field.startsWith('tag:');
              const dimId = isTag ? rule.field.slice(4) : '';
              const dimObj = isTag ? dimensions.find((d) => d.id === dimId) : undefined;
              const selectedNames = Array.isArray(rule.value) ? (rule.value as string[]) : [];

              return (
                <div
                  key={idx}
                  className="rounded-xl border border-slate-800 bg-slate-950/75 p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={rule.field}
                      onChange={(e) => handleFieldChange(idx, e.target.value)}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      <optgroup label="基础元数据">
                        <option value="year">发行年份</option>
                        <option value="singer">歌手</option>
                        <option value="title">歌名</option>
                        <option value="album">专辑</option>
                        <option value="rating">偏好星级</option>
                        <option value="is_liked">是否「我喜欢」</option>
                      </optgroup>
                      <optgroup label="多维标签">
                        {dimensions.map((d) => (
                          <option key={d.id} value={`tag:${d.id}`}>
                            标签 · {d.name}
                          </option>
                        ))}
                      </optgroup>
                    </select>

                    {/* Operator */}
                    {isTag && (
                      <select
                        value={rule.op}
                        onChange={(e) => updateRuleRow(idx, { op: e.target.value })}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                      >
                        <option value="in">包含任一</option>
                        <option value="all_in">同时包含</option>
                        <option value="not_in">排除</option>
                      </select>
                    )}

                    {rule.field === 'year' && (
                      <>
                        <select
                          value={rule.op}
                          onChange={(e) => {
                            const nextOp = e.target.value;
                            updateRuleRow(idx, {
                              op: nextOp,
                              value: nextOp === 'between' ? [2000, 2009] : 2000,
                            });
                          }}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                        >
                          <option value="between">介于</option>
                          <option value="gte">晚于等于 (≥)</option>
                          <option value="lte">早于等于 (≤)</option>
                        </select>
                        {rule.op === 'between' ? (
                          <div className="flex items-center gap-1.5 text-xs">
                            <input
                              type="number"
                              value={Array.isArray(rule.value) ? (rule.value[0] ?? '') : ''}
                              onChange={(e) => {
                                const arr = Array.isArray(rule.value) ? [...rule.value] : ['', ''];
                                arr[0] = e.target.value ? Number(e.target.value) : '';
                                updateRuleRow(idx, { value: arr });
                              }}
                              className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                              placeholder="2000"
                            />
                            <span className="text-slate-500">—</span>
                            <input
                              type="number"
                              value={Array.isArray(rule.value) ? (rule.value[1] ?? '') : ''}
                              onChange={(e) => {
                                const arr = Array.isArray(rule.value) ? [...rule.value] : ['', ''];
                                arr[1] = e.target.value ? Number(e.target.value) : '';
                                updateRuleRow(idx, { value: arr });
                              }}
                              className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                              placeholder="2009"
                            />
                          </div>
                        ) : (
                          <input
                            type="number"
                            value={String(rule.value ?? '')}
                            onChange={(e) =>
                              updateRuleRow(idx, { value: e.target.value ? Number(e.target.value) : '' })
                            }
                            className="w-24 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                          />
                        )}
                      </>
                    )}

                    {(rule.field === 'singer' || rule.field === 'title' || rule.field === 'album') && (
                      <>
                        <select
                          value={rule.op}
                          onChange={(e) => updateRuleRow(idx, { op: e.target.value })}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                        >
                          <option value="contains">包含</option>
                          <option value="not_contains">不包含</option>
                        </select>
                        <input
                          type="text"
                          value={String(rule.value ?? '')}
                          onChange={(e) => updateRuleRow(idx, { value: e.target.value })}
                          placeholder="输入关键词..."
                          className="w-44 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                        />
                      </>
                    )}

                    {rule.field === 'rating' && (
                      <>
                        <span className="text-xs text-slate-400">至少</span>
                        <select
                          value={String(rule.value ?? 4)}
                          onChange={(e) => updateRuleRow(idx, { op: 'gte', value: Number(e.target.value) })}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                        >
                          {[1, 2, 3, 4, 5].map((n) => (
                            <option key={n} value={n}>
                              ★ {n} 星及以上
                            </option>
                          ))}
                        </select>
                      </>
                    )}

                    {rule.field === 'is_liked' && (
                      <select
                        value={rule.value ? 'true' : 'false'}
                        onChange={(e) => updateRuleRow(idx, { op: 'eq', value: e.target.value === 'true' })}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
                      >
                        <option value="true">仅「我喜欢」中的歌曲</option>
                        <option value="false">不在「我喜欢」中的歌曲</option>
                      </select>
                    )}

                    <button
                      onClick={() => removeRuleRow(idx)}
                      className="ml-auto rounded-lg p-1 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400"
                      title="删除此条件"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  {/* Multi-select tag picker */}
                  {isTag && dimObj && (
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {dimObj.tags.length === 0 ? (
                        <span className="text-xs text-slate-500">该维度暂无标签</span>
                      ) : (
                        dimObj.tags.map((t) => {
                          const picked = selectedNames.includes(t.name);
                          return (
                            <button
                              key={t.id}
                              type="button"
                              onClick={() => {
                                const next = picked
                                  ? selectedNames.filter((x) => x !== t.name)
                                  : [...selectedNames, t.name];
                                updateRuleRow(idx, { value: next });
                              }}
                              className={`rounded-full px-2.5 py-0.5 text-xs transition-colors ${
                                picked
                                  ? rule.op === 'not_in'
                                    ? 'bg-rose-500/25 text-rose-200 border border-rose-500/50'
                                    : 'bg-emerald-500 text-slate-950 font-medium'
                                  : 'border border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-600'
                              }`}
                            >
                              {t.name}
                            </button>
                          );
                        })
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Options */}
          <div className="mt-4 flex flex-wrap items-center gap-5 text-xs text-slate-300">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={autoIncludeNew}
                onChange={(e) => setAutoIncludeNew(e.target.checked)}
                className="accent-emerald-500"
              />
              自动收录符合条件的新收藏
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={syncToQQ}
                onChange={(e) => setSyncToQQ(e.target.checked)}
                className="accent-emerald-500"
              />
              定时任务自动同步至 QQ 音乐
            </label>
            <span className="inline-flex items-center gap-1 text-emerald-400">
              <ShieldCheck className="h-3.5 w-3.5" /> 始终保留原始「我喜欢」
            </span>
          </div>

          {/* Live match preview */}
          {rulePreview && (
            <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs">
              <div className="flex items-center justify-between text-slate-300">
                <span>
                  实时规则预览：当前命中 <strong className="text-emerald-400">{rulePreview.total}</strong> 首歌曲
                </span>
              </div>
              {rulePreview.items.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {rulePreview.items.slice(0, 8).map((s) => (
                    <span
                      key={s.song_mid}
                      className="rounded-md bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300 border border-slate-800"
                    >
                      {s.title} · {s.singer_names}
                    </span>
                  ))}
                  {rulePreview.total > 8 && (
                    <span className="px-1 py-0.5 text-[11px] text-slate-500">
                      等 {rulePreview.total} 首...
                    </span>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="mt-4 flex justify-end gap-2">
            <button
              onClick={() => setEditing(false)}
              className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-xs text-slate-300 hover:bg-slate-700"
            >
              取消
            </button>
            <button
              onClick={handleSave}
              disabled={saving}
              className="rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              {saving ? '保存中...' : '保存智能歌单'}
            </button>
          </div>
        </div>
      )}

      {/* Smart Playlists Grid */}
      {smartPlaylists.length === 0 && !editing ? (
        <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center">
          <Sparkles className="mx-auto h-8 w-8 text-emerald-400/70" />
          <h3 className="mt-3 text-sm font-semibold text-white">还没有创建智能歌单</h3>
          <p className="mx-auto mt-1 max-w-md text-xs text-slate-400">
            你可以直接点击右上角「新建智能歌单」，或在「全部歌曲」中筛选好条件后点「＋ 创建智能歌单」，然后同步到 QQ 音乐客户端实现 AFK 连续播放。
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {smartPlaylists.map((sp) => {
            const selected = activeId === sp.id;
            const playUrl = pickPlaylistPlayUrl(sp);
            return (
              <div
                key={sp.id}
                onClick={() => onSelectId(sp.id)}
                className={`cursor-pointer rounded-2xl border p-4 transition-all ${
                  selected
                    ? 'border-emerald-500/50 bg-emerald-500/10'
                    : 'border-slate-800/90 bg-slate-900/50 hover:border-slate-700'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-semibold text-white">{sp.name}</h3>
                    {sp.description && (
                      <p className="mt-0.5 truncate text-xs text-slate-400">{sp.description}</p>
                    )}
                  </div>
                  <span className="shrink-0 rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
                    {sp.matched_count} 首
                  </span>
                </div>

                <div className="mt-3 flex flex-wrap gap-1">
                  {sp.rules.slice(0, 4).map((r, i) => (
                    <span
                      key={i}
                      className="rounded bg-slate-950/80 px-2 py-0.5 text-[11px] text-slate-300 border border-slate-800"
                    >
                      {summarizeRule(r, dimensions)}
                    </span>
                  ))}
                  {sp.rules.length > 4 && (
                    <span className="text-[11px] text-slate-500">+{sp.rules.length - 4} 条</span>
                  )}
                </div>

                <div
                  className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3"
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => void openWritebackModal(sp, false)}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/30"
                    >
                      <CloudUpload className="h-3.5 w-3.5" />
                      {sp.qq_dir_id ? '同步更新 QQ 歌单' : '同步到 QQ 音乐'}
                    </button>

                    {playUrl && (
                      <a
                        href={playUrl}
                        target={playUrl.startsWith('http') ? 'musicbox_qq_player' : undefined}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 hover:bg-slate-800"
                        title="在 QQ 音乐打开整张歌单连续播放"
                      >
                        打开歌单 <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      onClick={() => startEdit(sp)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                      title="编辑规则"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button
                      onClick={() => void handleDelete(sp)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-500/15 hover:text-rose-400"
                      title="删除智能歌单"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Active Smart Playlist Matched Songs */}
      {activeId && (
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
            <div className="text-sm font-semibold text-white">
              {detail ? `「${detail.name}」实时命中歌曲 (${detail.total} 首)` : '加载中...'}
            </div>
            {detail && (
              <div className="flex items-center gap-2 text-xs text-slate-400">
                {detail.last_synced_at && (
                  <span>上次同步：{new Date(detail.last_synced_at).toLocaleString('zh-CN')}</span>
                )}
              </div>
            )}
          </div>

          {loadingDetail ? (
            <div className="py-12 text-center text-xs text-slate-400">正在匹配歌曲...</div>
          ) : !detail || detail.songs.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-400">
              当前没有符合规则的歌曲（可先在设置页执行「免费补全全部曲库元数据」或放宽规则）。
            </div>
          ) : (
            <div className="divide-y divide-slate-800/60">
              {detail.songs.map((song, idx) => (
                <div
                  key={song.song_mid}
                  onClick={() => onSelectSong(song)}
                  className="flex cursor-pointer items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-slate-800/40"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="w-6 shrink-0 text-xs text-slate-500">{idx + 1}</span>
                    <div className="min-w-0">
                      <div className="truncate font-medium text-slate-100">{song.title}</div>
                      <div className="truncate text-xs text-slate-400">
                        {song.singer_names} {song.release_year ? `· ${song.release_year}` : ''}
                      </div>
                    </div>
                  </div>
                  <a
                    href={pickSongPlayUrl(song)}
                    target={pickSongPlayUrl(song).startsWith('http') ? 'musicbox_qq_player' : undefined}
                    onClick={(e) => e.stopPropagation()}
                    className="shrink-0 text-xs text-emerald-400 hover:underline"
                  >
                    打开
                  </a>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Guarded QQ Music Write-Back Modal */}
      {wbOpen && wbTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs">
          <div className="w-full max-w-xl rounded-2xl border border-slate-700 bg-slate-950 p-5 shadow-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
              <div>
                <h3 className="flex items-center gap-2 text-base font-semibold text-white">
                  <CloudUpload className="h-5 w-5 text-emerald-400" />
                  安全同步至 QQ 音乐：{wbTarget.name}
                </h3>
                <p className="mt-1 text-xs text-slate-400">
                  受控四道安全护栏：写前探针校验 + 差异哈希确认 + 每批 ≤20 首回读验证 + 绝不触碰「我喜欢」。
                </p>
              </div>
              <button
                onClick={() => setWbOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              {wbLoading ? (
                <div className="py-10 text-center text-slate-400">正在连接 QQ 音乐计算差异预览...</div>
              ) : !wbPreview ? (
                <div className="py-8 text-center text-rose-400">无法生成差异预览，请确认 QQ 音乐登录态有效。</div>
              ) : (
                <>
                  {/* Write probe gate */}
                  <div
                    className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3 ${
                      wbPreview.write_enabled
                        ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
                        : 'border-amber-500/35 bg-amber-500/10 text-amber-200'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      {wbPreview.write_enabled ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      ) : (
                        <AlertTriangle className="h-4 w-4 text-amber-400" />
                      )}
                      <span>
                        {wbPreview.write_enabled
                          ? '写前探针已通过，可执行受控同步'
                          : '尚未运行写前探针（需先用临时歌单验证接口可用，通过后自动清理临时歌单）'}
                      </span>
                    </div>
                    {!wbPreview.write_enabled && (
                      <button
                        onClick={handleRunProbe}
                        disabled={wbProbing}
                        className="rounded-lg bg-amber-400 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-300 disabled:opacity-50"
                      >
                        {wbProbing ? '探针检测中...' : '运行写前探针'}
                      </button>
                    )}
                  </div>

                  {/* Diff summary */}
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                      <div className="text-slate-400">目标动作</div>
                      <div className="mt-1 font-semibold text-white">
                        {wbPreview.will_create_playlist ? '新建歌单' : '增量更新'}
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                      <div className="text-slate-400">将新增歌曲</div>
                      <div className="mt-1 text-base font-bold text-emerald-400">
                        +{wbPreview.add_count}
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                      <div className="text-slate-400">将移除歌曲</div>
                      <div className="mt-1 text-base font-bold text-rose-400">
                        -{wbPreview.remove_count}
                      </div>
                    </div>
                  </div>

                  <label className="inline-flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={wbRemoveExtra}
                      onChange={(e) => void openWritebackModal(wbTarget, e.target.checked)}
                      className="accent-rose-500"
                    />
                    同时移除目标歌单中不再符合规则的歌曲（默认关闭，只增不删更安全）
                  </label>

                  {wbPreview.to_add_samples.length > 0 && (
                    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
                      <div className="mb-1.5 font-medium text-emerald-300">
                        待新增歌曲预览（前 {wbPreview.to_add_samples.length} 首）
                      </div>
                      <div className="max-h-36 space-y-1 overflow-y-auto text-[11px] text-slate-300">
                        {wbPreview.to_add_samples.map((s) => (
                          <div key={s.song_mid} className="truncate">
                            + {s.title} — <span className="text-slate-500">{s.singer_names}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="text-[11px] text-slate-500">
                    预览校验哈希：<code>{wbPreview.preview_hash.slice(0, 20)}...</code>
                    {wbPreview.skipped_missing_id > 0 && (
                      <span className="ml-2 text-amber-400">
                        （跳过 {wbPreview.skipped_missing_id} 首缺少 song_id 的异常曲目）
                      </span>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="mt-5 flex justify-end gap-2 border-t border-slate-800 pt-3">
              <button
                onClick={() => setWbOpen(false)}
                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-xs text-slate-300 hover:bg-slate-700"
              >
                取消
              </button>
              <button
                onClick={handleApplyWriteback}
                disabled={
                  !wbPreview ||
                  !wbPreview.write_enabled ||
                  wbApplying ||
                  (wbPreview.add_count === 0 && wbPreview.remove_count === 0 && !wbPreview.will_create_playlist)
                }
                className="rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-40"
              >
                {wbApplying
                  ? '正在分批写入并回读验证...'
                  : wbPreview && wbPreview.add_count === 0 && wbPreview.remove_count === 0 && !wbPreview.will_create_playlist
                    ? '已是最新，无需写入'
                    : '确认同步至 QQ 音乐'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
