import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Copy,
  Database,
  Download,
  KeyRound,
  Lock,
  Play,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Square,
  Zap,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AIConfig,
  AITagJobState,
  EnrichJobState,
  NetworkInfo,
  ScheduleConfig,
  SyncRun,
} from '../types';

interface Props {
  onLibraryChanged: () => void;
  onNotify: (msg: string, tone?: 'ok' | 'err') => void;
}

export function SettingsView({ onLibraryChanged, onNotify }: Props) {
  const [qqStatus, setQqStatus] = useState<{
    logged_in: boolean;
    read_only_mode: boolean;
    account_hint?: string;
    liked_song_count?: number;
  } | null>(null);
  const [syncRuns, setSyncRuns] = useState<SyncRun[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [backingUp, setBackingUp] = useState(false);

  // Enrichment job
  const [enrichJob, setEnrichJob] = useState<EnrichJobState | null>(null);
  const [enrichScope, setEnrichScope] = useState<'unenriched' | 'liked_only' | 'all'>('unenriched');

  // Schedule & LAN network
  const [schedule, setSchedule] = useState<ScheduleConfig | null>(null);
  const [savingSched, setSavingSched] = useState(false);
  const [runningPipeline, setRunningPipeline] = useState(false);
  const [networkInfo, setNetworkInfo] = useState<NetworkInfo | null>(null);
  const [pinInput, setPinInput] = useState('');
  const [savingPin, setSavingPin] = useState(false);

  // AI config
  const [aiCfg, setAiCfg] = useState<AIConfig | null>(null);
  const [preset, setPreset] = useState('deepseek');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [model, setModel] = useState('');
  const [batchSize, setBatchSize] = useState(15);
  const [customPrompt, setCustomPrompt] = useState('');
  const [savingAi, setSavingAi] = useState(false);
  const [testingAi, setTestingAi] = useState(false);

  // AI tagging job
  const [aiJob, setAiJob] = useState<AITagJobState | null>(null);
  const [aiScope, setAiScope] = useState('liked_pending');
  const [aiLimit, setAiLimit] = useState('30');

  const loadAll = async () => {
    try {
      const [qq, runs, cfg, aiSt, enrSt, sched, net] = await Promise.all([
        api.qqStatus(),
        api.listSyncRuns(),
        api.getAIConfig(),
        api.getAITaggingStatus(),
        api.getEnrichmentStatus(),
        api.getSchedule(),
        api.getNetworkInfo(),
      ]);
      setQqStatus({
        logged_in: qq.logged_in,
        read_only_mode: qq.read_only_mode,
        account_hint: qq.qqmusic?.account_hint as string | undefined,
        liked_song_count: qq.qqmusic?.liked_song_count as number | undefined,
      });
      setSyncRuns(runs);
      setAiCfg(cfg);
      setPreset(cfg.provider_preset);
      setBaseUrl(cfg.base_url);
      setModel(cfg.model);
      setBatchSize(cfg.batch_size);
      setCustomPrompt(cfg.custom_prompt);
      setAiJob(aiSt);
      setEnrichJob(enrSt);
      setSchedule(sched);
      setNetworkInfo(net);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '加载设置失败', 'err');
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  // Poll background jobs while running
  useEffect(() => {
    const running = aiJob?.status === 'running' || enrichJob?.status === 'running';
    if (!running) return;
    const timer = window.setInterval(async () => {
      try {
        if (aiJob?.status === 'running') {
          const st = await api.getAITaggingStatus();
          setAiJob(st);
          if (st.status !== 'running') {
            onLibraryChanged();
            setSyncRuns(await api.listSyncRuns());
          }
        }
        if (enrichJob?.status === 'running') {
          const es = await api.getEnrichmentStatus();
          setEnrichJob(es);
          if (es.status !== 'running') {
            onLibraryChanged();
            setSyncRuns(await api.listSyncRuns());
          }
        }
      } catch {
        // ignore transient polling error
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [aiJob?.status, enrichJob?.status]);

  const handleReadOnlySync = async () => {
    setSyncing(true);
    try {
      const run = await api.syncReadonly({ include_playlists: true, enrich_metadata: false });
      const removed = Number(run.stats.songs_removed ?? 0);
      onNotify(
        `同步完成：我喜欢 ${run.stats.liked_total ?? 0} 首，新增 ${run.stats.new_songs ?? 0} 首${removed > 0 ? `，清理已删 ${removed} 首` : ''}`
      );
      onLibraryChanged();
      setSyncRuns(await api.listSyncRuns());
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '只读同步失败', 'err');
    } finally {
      setSyncing(false);
    }
  };

  const handleStartEnrich = async () => {
    try {
      const st = await api.startEnrichment(undefined, enrichScope);
      setEnrichJob(st);
      onNotify('已启动免费元数据补全（自动提取年代 / 语种 / 地区 / 流派 / 节奏 / 版本，无需 AI）');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '启动元数据补全失败', 'err');
    }
  };

  const handleSaveSchedule = async (patch: Partial<ScheduleConfig>) => {
    if (!schedule) return;
    setSavingSched(true);
    try {
      const next = await api.updateSchedule({
        enabled: patch.enabled ?? schedule.enabled,
        interval_minutes: patch.interval_minutes ?? schedule.interval_minutes,
        auto_enrich: patch.auto_enrich ?? schedule.auto_enrich,
        auto_sync_smart_playlists: patch.auto_sync_smart_playlists ?? schedule.auto_sync_smart_playlists,
      });
      setSchedule(next);
      onNotify('后台定时同步设置已保存');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '保存定时设置失败', 'err');
    } finally {
      setSavingSched(false);
    }
  };

  const handleRunPipelineNow = async () => {
    setRunningPipeline(true);
    try {
      const res = await api.runScheduleNow();
      const enrichedNew = (res.enriched_new as number) || 0;
      const syncedCount = Array.isArray(res.smart_playlists_synced) ? res.smart_playlists_synced.length : 0;
      onNotify(`自动同步流水线完成：补全 ${enrichedNew} 首元数据，同步 ${syncedCount} 张智能歌单`);
      onLibraryChanged();
      setSchedule(await api.getSchedule());
      setSyncRuns(await api.listSyncRuns());
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '执行自动流水线失败', 'err');
    } finally {
      setRunningPipeline(false);
    }
  };

  const handleSavePin = async (clear = false) => {
    setSavingPin(true);
    try {
      const res = await api.setLanPin(clear ? { clear_pin: true } : { pin: pinInput.trim() });
      setNetworkInfo((prev) => (prev ? { ...prev, pin_enabled: res.pin_enabled } : prev));
      setPinInput('');
      onNotify(clear ? '已关闭局域网访问口令' : '已启用局域网访问口令（仅非本机访问需输入）');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '设置口令失败', 'err');
    } finally {
      setSavingPin(false);
    }
  };

  const handleCancelEnrich = async () => {
    const res = await api.cancelEnrichment();
    setEnrichJob(res.state);
    onNotify('已请求停止元数据补全');
  };

  const handleBackup = async () => {
    setBackingUp(true);
    try {
      const res = await api.exportBackup();
      onNotify(`本地备份已导出（${res.song_count} 首）：${res.backup_dir}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '导出备份失败', 'err');
    } finally {
      setBackingUp(false);
    }
  };

  const handlePresetSelect = (presetId: string) => {
    setPreset(presetId);
    const found = aiCfg?.presets.find((p) => p.id === presetId);
    if (found) {
      setBaseUrl(found.base_url);
      setModel(found.default_model);
    }
  };

  const handleSaveAIConfig = async () => {
    setSavingAi(true);
    try {
      const updated = await api.updateAIConfig({
        provider_preset: preset,
        base_url: baseUrl,
        api_key: apiKeyInput.trim() || undefined,
        model,
        batch_size: batchSize,
        custom_prompt: customPrompt,
      });
      setAiCfg(updated);
      setApiKeyInput('');
      onNotify('AI 模型配置已保存（API Key 已用 Windows DPAPI 加密存储）');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '保存失败', 'err');
    } finally {
      setSavingAi(false);
    }
  };

  const handleTestAI = async () => {
    setTestingAi(true);
    try {
      const res = await api.testAIConfig();
      onNotify(`连接成功！模型 ${res.model} 响应正常`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '连接测试失败', 'err');
    } finally {
      setTestingAi(false);
    }
  };

  const handleStartAITagging = async () => {
    try {
      const parsedLimit = aiLimit.trim() ? Number(aiLimit.trim()) : undefined;
      const st = await api.startAITagging({
        scope: aiScope,
        limit: parsedLimit && parsedLimit > 0 ? parsedLimit : undefined,
      });
      setAiJob(st);
      if (st.total === 0) {
        onNotify('当前范围内没有需要分类的歌曲');
      } else {
        onNotify(`已开始 AI 批量分类，共 ${st.total} 首歌曲`);
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '启动 AI 分类失败', 'err');
    }
  };

  const handleCancelAI = async () => {
    const res = await api.cancelAITagging();
    setAiJob(res.state);
    onNotify('已请求停止 AI 批量分类（已完成批次已保存）');
  };

  const handleResetAITags = async () => {
    if (!window.confirm('确定清空之前 AI 生成的标签吗？（你手动修改锁定的标签与免费规则补全的年代/语种/地区/流派/节奏/版本会完整保留）')) {
      return;
    }
    try {
      const res = await api.resetAITags();
      onNotify(`已清空 ${res.deleted_ai_tags} 条 AI 标签（重置 ${res.reset_songs} 首为待分类），现在可以调整提示词后重新试跑`);
      onLibraryChanged();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : '清空 AI 标签失败', 'err');
    }
  };

  return (
    <div className="space-y-6">
      {/* QQ Music Readonly Sync Section */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Database className="h-5 w-5 text-emerald-400" /> QQ 音乐同步与本地备份
            </h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 ${
                  qqStatus?.logged_in
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-amber-500/15 text-amber-300'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {qqStatus?.logged_in
                  ? `已登录 QQ 音乐 (${qqStatus.account_hint ?? 'DPAPI 会话有效'})`
                  : '未检测到本地登录态，请先双击 scripts/login_qqmusic.bat 扫码'}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-sky-500/15 px-2.5 py-0.5 text-sky-300">
                <ShieldCheck className="h-3.5 w-3.5" />
                安全护栏：默认只读；智能歌单回写需探针+确认，永不碰「我喜欢」
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={handleReadOnlySync}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              {syncing ? '同步中...' : '增量只读同步'}
            </button>

            <select
              value={enrichScope}
              onChange={(e) => setEnrichScope(e.target.value as 'unenriched' | 'liked_only' | 'all')}
              className="rounded-xl border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
              title="免费补全范围"
            >
              <option value="unenriched">补全范围：未补全歌曲（全曲库）</option>
              <option value="liked_only">补全范围：仅「我喜欢」未补全</option>
              <option value="all">补全范围：全部重刷（含语种/流派）</option>
            </select>

            {enrichJob?.status === 'running' ? (
              <button
                onClick={handleCancelEnrich}
                className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/20 px-3.5 py-2 text-xs font-medium text-rose-300 hover:bg-rose-500/30"
              >
                <Square className="h-3.5 w-3.5" /> 停止补全 ({enrichJob.processed}/{enrichJob.total})
              </button>
            ) : (
              <button
                onClick={handleStartEnrich}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-500/40 bg-amber-500/15 px-3.5 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25"
              >
                <Zap className="h-3.5 w-3.5 text-amber-400" /> 免费补全年份/语种/流派（无需 AI）
              </button>
            )}

            <button
              onClick={handleBackup}
              disabled={backingUp}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              {backingUp ? '导出中...' : '导出 JSON/CSV/SQLite 备份'}
            </button>
          </div>
        </div>

        {/* Enrich Progress */}
        {enrichJob && enrichJob.status !== 'idle' && (
          <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs">
            <div className="flex items-center justify-between text-slate-300">
              <span>
                元数据补全状态：<strong>{enrichJob.status}</strong>（已补全 {enrichJob.enriched} 首
                {enrichJob.errors > 0 ? `，失败批次 ${enrichJob.errors}` : ''}）
              </span>
              <span>
                {enrichJob.processed} / {enrichJob.total || '?'}
              </span>
            </div>
            {enrichJob.total > 0 && (
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-amber-400 transition-all"
                  style={{ width: `${Math.min(100, (enrichJob.processed / enrichJob.total) * 100)}%` }}
                />
              </div>
            )}
          </div>
        )}
      </div>

      {/* AI Configuration (OpenAI-Compatible) */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <KeyRound className="h-5 w-5 text-sky-400" /> AI 分类模型配置（OpenAI 兼容接口）
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              支持 DeepSeek / 通义千问 / Gemini / OpenAI / 本地 Ollama，API Key 使用 Windows DPAPI 本地加密保存。
            </p>
          </div>
        </div>

        {/* Preset Pills */}
        <div className="mb-4 flex flex-wrap gap-2">
          {aiCfg?.presets.map((p) => (
            <button
              key={p.id}
              onClick={() => handlePresetSelect(p.id)}
              className={`rounded-full px-3 py-1 text-xs transition-colors ${
                preset === p.id
                  ? 'bg-sky-500 text-slate-950 font-semibold'
                  : 'border border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500'
              }`}
            >
              {p.name}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <label className="text-xs text-slate-400">Base URL</label>
            <input
              type="text"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.deepseek.com/v1"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="text-xs text-slate-400">Model 名称</label>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="deepseek-chat / qwen-plus / gemini-2.5-flash"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="text-xs text-slate-400">
              API Key{' '}
              {aiCfg?.has_api_key && (
                <span className="text-emerald-400">（已保存：{aiCfg.api_key_masked}）</span>
              )}
            </label>
            <input
              type="password"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder={aiCfg?.has_api_key ? '留空保持当前加密 Key 不变，输入新 Key 将覆盖' : '粘贴你的 API Key（Ollama 可留空）'}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="text-xs text-slate-400">单批歌曲数（建议 10–20）</label>
            <input
              type="number"
              min={1}
              max={30}
              value={batchSize}
              onChange={(e) => setBatchSize(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div className="md:col-span-2">
            <label className="text-xs text-slate-400">补充分类偏好提示词（可选）</label>
            <textarea
              rows={2}
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              placeholder="例如：日语二次元/动漫歌曲优先归类到日语+日本，并结合氛围标注热血或治愈..."
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button
            onClick={handleSaveAIConfig}
            disabled={savingAi}
            className="rounded-xl bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
          >
            {savingAi ? '保存中...' : '保存配置'}
          </button>
          <button
            onClick={handleTestAI}
            disabled={testingAi}
            className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            {testingAi ? '测试中...' : '测试模型连通性'}
          </button>
        </div>
      </div>

      {/* Batch AI Auto-Tagging Console */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
        <h2 className="flex items-center gap-2 text-base font-semibold text-white">
          <Sparkles className="h-5 w-5 text-violet-400" /> AI 批量自动打标签控制台
        </h2>
        <p className="mt-1 text-xs text-slate-400">
          自动跳过你人工锁定（🔒）的维度；建议先设上限 20~30 首试跑效果，满意后再全量运行。
        </p>

        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div>
            <label className="block text-xs text-slate-400">分类范围</label>
            <select
              value={aiScope}
              onChange={(e) => setAiScope(e.target.value)}
              className="mt-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-violet-500 focus:outline-none"
            >
              <option value="liked_pending">我喜欢 — 仅待分类/失败</option>
              <option value="pending">全部曲库 — 仅待分类/失败</option>
              <option value="needs_review">低置信度待复核</option>
              <option value="failed">仅失败重试</option>
              <option value="all_liked">我喜欢 — 全部重跑（保留人工锁定）</option>
              <option value="all">全部曲库 — 全部重跑（保留人工锁定）</option>
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-400">本次上限（留空不限）</label>
            <input
              type="number"
              min={1}
              value={aiLimit}
              onChange={(e) => setAiLimit(e.target.value)}
              placeholder="如 30"
              className="mt-1 w-28 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-violet-500 focus:outline-none"
            />
          </div>

          {aiJob?.status === 'running' ? (
            <button
              onClick={handleCancelAI}
              className="inline-flex items-center gap-1.5 rounded-xl bg-rose-500/20 px-4 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/30"
            >
              <Square className="h-3.5 w-3.5" /> 暂停 / 取消任务
            </button>
          ) : (
            <>
              <button
                onClick={handleStartAITagging}
                className="inline-flex items-center gap-1.5 rounded-xl bg-violet-500 px-4 py-2 text-xs font-semibold text-white hover:bg-violet-400"
              >
                <Play className="h-3.5 w-3.5" /> 开始 AI 批量分类
              </button>
              <button
                onClick={() => void handleResetAITags()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
                title="仅清除 AI 打上的标签，保留人工锁定与免费规则标签"
              >
                清空旧 AI 标签重跑
              </button>
            </>
          )}
        </div>

        {/* AI Job Progress */}
        {aiJob && aiJob.status !== 'idle' && (
          <div className="mt-4 space-y-3 rounded-xl border border-slate-800 bg-slate-950/70 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 text-slate-300">
              <span>
                任务状态：<strong>{aiJob.status}</strong> · 批次 {aiJob.current_batch}/{aiJob.total_batches} · 成功{' '}
                <span className="text-emerald-400">{aiJob.succeeded}</span> · 失败{' '}
                <span className="text-rose-400">{aiJob.failed}</span> · 跳过锁定维度{' '}
                <span className="text-amber-300">{aiJob.skipped_locked_dims}</span>
              </span>
              <span>
                {aiJob.processed} / {aiJob.total}
              </span>
            </div>
            {aiJob.total > 0 && (
              <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-violet-500 to-emerald-400 transition-all"
                  style={{ width: `${Math.min(100, (aiJob.processed / aiJob.total) * 100)}%` }}
                />
              </div>
            )}
            {aiJob.error && <div className="text-rose-400">错误提示：{aiJob.error}</div>}
            {aiJob.recent_results.length > 0 && (
              <div className="max-h-40 space-y-1 overflow-y-auto pt-1 text-[11px] text-slate-400">
                {aiJob.recent_results.slice().reverse().map((r) => (
                  <div key={r.song_mid} className="flex items-center justify-between">
                    <span className="truncate text-slate-200">{r.title}</span>
                    <span>
                      新增 {r.applied_tags} 标签 · 置信度 {Math.round(r.confidence * 100)}%
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Background Incremental Auto-Sync & Mobile LAN PWA */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Scheduler Card */}
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <Clock className="h-5 w-5 text-emerald-400" /> 后台定时增量同步
            </h2>
            <button
              onClick={handleRunPipelineNow}
              disabled={runningPipeline}
              className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {runningPipeline ? '执行中...' : '立即执行一次'}
            </button>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            在 QQ 音乐随手点红心后，按计划自动拉取新收藏 → 免费补齐年代/语种/流派 → 自动同步已开启回写的智能歌单。
          </p>

          {schedule && (
            <div className="mt-4 space-y-3 text-xs text-slate-300">
              <label className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5">
                <span>开启定时自动同步</span>
                <input
                  type="checkbox"
                  disabled={savingSched}
                  checked={schedule.enabled}
                  onChange={(e) => void handleSaveSchedule({ enabled: e.target.checked })}
                  className="h-4 w-4 accent-emerald-500"
                />
              </label>

              <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5">
                <span>执行间隔</span>
                <select
                  disabled={savingSched}
                  value={schedule.interval_minutes}
                  onChange={(e) => void handleSaveSchedule({ interval_minutes: Number(e.target.value) })}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
                >
                  <option value={60}>每 1 小时</option>
                  <option value={180}>每 3 小时</option>
                  <option value={360}>每 6 小时（推荐）</option>
                  <option value={720}>每 12 小时</option>
                  <option value={1440}>每 24 小时</option>
                </select>
              </div>

              <label className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5">
                <span>同步后自动免费补全新增歌曲元数据</span>
                <input
                  type="checkbox"
                  disabled={savingSched}
                  checked={schedule.auto_enrich}
                  onChange={(e) => void handleSaveSchedule({ auto_enrich: e.target.checked })}
                  className="h-4 w-4 accent-emerald-500"
                />
              </label>

              <label className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5">
                <span>自动将「已开启同步」的智能歌单增量写回 QQ 音乐</span>
                <input
                  type="checkbox"
                  disabled={savingSched}
                  checked={schedule.auto_sync_smart_playlists}
                  onChange={(e) =>
                    void handleSaveSchedule({ auto_sync_smart_playlists: e.target.checked })
                  }
                  className="h-4 w-4 accent-emerald-500"
                />
              </label>

              {schedule.last_run_at && (
                <div className="text-[11px] text-slate-500">
                  上次自动执行：{new Date(schedule.last_run_at).toLocaleString('zh-CN')}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Mobile PWA & LAN Access Card */}
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Smartphone className="h-5 w-5 text-sky-400" /> 手机端 PWA 与局域网访问
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            电脑双击 <code>scripts/start_lan.bat</code> 启动局域网模式后，同 Wi-Fi 下手机打开下方地址即可「添加到主屏幕」像 App 一样使用，点击歌曲/歌单自动走移动端 H5 唤起 QQ 音乐。
          </p>

          <div className="mt-4 space-y-3 text-xs">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="text-slate-400">本机局域网访问地址</div>
              {networkInfo && networkInfo.lan_urls.length > 0 ? (
                <div className="mt-2 space-y-1.5">
                  {networkInfo.lan_urls.map((url) => (
                    <div key={url} className="flex items-center justify-between gap-2">
                      <code className="text-emerald-300">{url}</code>
                      <button
                        onClick={() => {
                          void navigator.clipboard.writeText(url);
                          onNotify(`已复制局域网地址：${url}`);
                        }}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-800"
                      >
                        <Copy className="h-3 w-3" /> 复制
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="mt-1 text-slate-500">未检测到局域网 IP</div>
              )}
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-medium text-slate-200">
                  <Lock className="h-3.5 w-3.5 text-amber-400" />
                  局域网访问口令（可选）
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] ${
                    networkInfo?.pin_enabled
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  {networkInfo?.pin_enabled ? '已开启' : '未开启'}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-slate-500">
                开启后，仅手机等非本机局域网设备需要输入一次口令；本机 127.0.0.1 免密直通。
              </p>
              <div className="mt-2.5 flex gap-2">
                <input
                  type="password"
                  value={pinInput}
                  onChange={(e) => setPinInput(e.target.value)}
                  placeholder="设置 4 位以上口令..."
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                />
                <button
                  onClick={() => void handleSavePin(false)}
                  disabled={savingPin || pinInput.trim().length < 4}
                  className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-40"
                >
                  设置
                </button>
                {networkInfo?.pin_enabled && (
                  <button
                    onClick={() => void handleSavePin(true)}
                    disabled={savingPin}
                    className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-700"
                  >
                    关闭
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Sync Run History */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
        <h3 className="mb-3 text-sm font-semibold text-white">最近运行记录</h3>
        {syncRuns.length === 0 ? (
          <p className="text-xs text-slate-500">暂无运行记录。</p>
        ) : (
          <div className="space-y-2 text-xs">
            {syncRuns.slice(0, 10).map((run) => (
              <div
                key={run.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-950/70 px-3 py-2"
              >
                <div className="flex items-center gap-2">
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                    {run.run_type}
                  </span>
                  <span
                    className={
                      run.status === 'completed'
                        ? 'text-emerald-400'
                        : run.status === 'failed'
                          ? 'text-rose-400'
                          : 'text-amber-300'
                    }
                  >
                    {run.status}
                  </span>
                </div>
                <span className="text-slate-500">
                  {new Date(run.started_at).toLocaleString('zh-CN')}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
