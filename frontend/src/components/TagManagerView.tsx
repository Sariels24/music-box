import { useState } from 'react';
import { Plus, Tags, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { TagDimension } from '../types';

interface Props {
  dimensions: TagDimension[];
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, tone?: 'ok' | 'err') => void;
}

export function TagManagerView({ dimensions, onRefresh, onNotify }: Props) {
  const [newTagText, setNewTagText] = useState<Record<string, string>>({});
  const [newDimName, setNewDimName] = useState('');
  const [newDimMulti, setNewDimMulti] = useState(true);
  const [newDimAI, setNewDimAI] = useState(false);

  const handleAddTag = async (dimId: string) => {
    const name = (newTagText[dimId] || '').trim();
    if (!name) return;
    try {
      await api.createTag({ dimension_id: dimId, name });
      setNewTagText((prev) => ({ ...prev, [dimId]: '' }));
      await onRefresh();
      onNotify(`已添加标签「${name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '添加失败', 'err');
    }
  };

  const handleDeleteTag = async (tagId: number, name: string) => {
    if (!window.confirm(`确定删除标签「${name}」吗？已关联歌曲上的该标签也会移除。`)) return;
    try {
      await api.deleteTag(tagId);
      await onRefresh();
      onNotify(`已删除标签「${name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  const handleCreateDimension = async () => {
    const name = newDimName.trim();
    if (!name) return;
    try {
      await api.createDimension({
        name,
        is_multi_select: newDimMulti,
        is_ai_managed: newDimAI,
      });
      setNewDimName('');
      await onRefresh();
      onNotify(`已新增自定义维度「${name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '新增维度失败', 'err');
    }
  };

  const handleToggleDimensionAI = async (dim: TagDimension) => {
    try {
      await api.updateDimension(dim.id, { is_ai_managed: !dim.is_ai_managed });
      await onRefresh();
      onNotify(
        !dim.is_ai_managed
          ? `已开启「${dim.name}」的 AI 自动打标`
          : `已关闭「${dim.name}」的 AI 自动打标（仅由你人工维护）`
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '更新维度设置失败', 'err');
    }
  };

  const handleToggleDimensionVisible = async (dim: TagDimension) => {
    try {
      await api.updateDimension(dim.id, { is_visible: !dim.is_visible });
      await onRefresh();
      onNotify(
        !dim.is_visible
          ? `已在筛选栏恢复显示「${dim.name}」`
          : `已在筛选栏隐藏「${dim.name}」（可随时在此重新显示）`
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '更新显示状态失败', 'err');
    }
  };

  const handleDeleteDimension = async (dim: TagDimension) => {
    if (!window.confirm(`确定删除自定义维度「${dim.name}」及其所有标签吗？`)) return;
    try {
      await api.deleteDimension(dim.id);
      await onRefresh();
      onNotify(`已删除维度「${dim.name}」`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            <Tags className="h-5 w-5 text-emerald-400" /> 标签体系管理
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            自由增删各维度的候选标签；AI 分类时会自动读取所有启用「AI 参与」的维度与标签。
          </p>
        </div>
      </div>

      {/* Create custom dimension */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="text-sm font-medium text-slate-200">新建自定义维度</div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <input
            type="text"
            value={newDimName}
            onChange={(e) => setNewDimName(e.target.value)}
            placeholder="例如：乐器、声线、收藏来源"
            className="w-60 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500 focus:outline-none"
          />
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={newDimMulti}
              onChange={(e) => setNewDimMulti(e.target.checked)}
              className="accent-emerald-500"
            />
            允许多选
          </label>
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={newDimAI}
              onChange={(e) => setNewDimAI(e.target.checked)}
              className="accent-emerald-500"
            />
            允许 AI 自动打标
          </label>
          <button
            onClick={handleCreateDimension}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
          >
            <Plus className="h-3.5 w-3.5" /> 新建维度
          </button>
        </div>
      </div>

      {/* Dimension grid */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {dimensions.map((dim) => (
          <div
            key={dim.id}
            className="flex flex-col justify-between rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4"
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-semibold text-white">{dim.name}</h3>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-400">
                    {dim.is_multi_select ? '多选' : '单选'}
                  </span>
                  <button
                    onClick={() => void handleToggleDimensionVisible(dim)}
                    className={`rounded px-2 py-0.5 text-[11px] transition-colors ${
                      dim.is_visible
                        ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25'
                        : 'bg-slate-800/90 text-slate-500 border border-slate-700 hover:text-slate-200'
                    }`}
                    title="点击切换：是否在主筛选栏与歌曲抽屉中显示该维度"
                  >
                    {dim.is_visible ? '筛选栏：显示' : '筛选栏：已隐藏'}
                  </button>
                  <button
                    onClick={() => void handleToggleDimensionAI(dim)}
                    className={`rounded px-2 py-0.5 text-[11px] transition-colors ${
                      dim.is_ai_managed
                        ? 'bg-sky-500/20 text-sky-300 border border-sky-500/35 hover:bg-sky-500/30'
                        : 'bg-slate-800/90 text-slate-400 border border-slate-700 hover:text-slate-200'
                    }`}
                    title="点击切换：是否允许 AI 批量分类时为该维度打标"
                  >
                    {dim.is_ai_managed ? 'AI 参与：开' : 'AI 参与：关'}
                  </button>
                </div>
                {!dim.is_builtin && (
                  <button
                    onClick={() => handleDeleteDimension(dim)}
                    className="rounded p-1 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400"
                    title="删除自定义维度"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>

              <div className="mt-3 flex flex-wrap gap-1.5">
                {dim.tags.length === 0 ? (
                  <span className="text-xs text-slate-500">暂无标签，在下方添加</span>
                ) : (
                  dim.tags.map((tag) => (
                    <span
                      key={tag.id}
                      className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/80 bg-slate-950 px-2.5 py-1 text-xs text-slate-200"
                    >
                      {tag.name}
                      <button
                        onClick={() => handleDeleteTag(tag.id, tag.name)}
                        className="text-slate-500 hover:text-rose-400"
                        title="删除此标签"
                      >
                        ×
                      </button>
                    </span>
                  ))
                )}
              </div>
            </div>

            <div className="mt-4 flex gap-2 border-t border-slate-800/70 pt-3">
              <input
                type="text"
                value={newTagText[dim.id] ?? ''}
                onChange={(e) => setNewTagText((prev) => ({ ...prev, [dim.id]: e.target.value }))}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleAddTag(dim.id);
                }}
                placeholder={`为「${dim.name}」添加新标签...`}
                className="flex-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
              />
              <button
                onClick={() => handleAddTag(dim.id)}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
              >
                <Plus className="h-3.5 w-3.5" /> 添加
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
