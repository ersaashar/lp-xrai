import { useEffect, useState } from 'react';
import {
  Save,
  RefreshCw,
  Settings as SettingsIcon,
  AlertCircle,
  RotateCcw,
  Cpu,
  Camera,
  Cloud,
} from 'lucide-react';
import { Config, DuplicateBackfillStatus, ModelOption, Stats } from './types';
import { useAppStore } from '../../stores/useAppStore';
import { DeviceInfoSection } from './components/DeviceInfoSection';
import { CloudIntegrationSection } from './components/CloudIntegrationSection';
import { CameraSection } from './components/CameraSection';
import { InferenceSection } from './components/InferenceSection';
import { BaggageSection } from './components/BaggageSection';
import { TrackingSection } from './components/TrackingSection';
import { apiFetchJson, buildApiUrl } from '../../lib/api';
import { useT } from '../../i18n/useT';

const normalizePath = (p: string) =>
  p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

export function Settings() {
  const t = useT();
  const [config, setConfig] = useState<Config | null>(null);
  const [modelOptions, setModelOptions] = useState<ModelOption[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [msg, setMsg] = useState("");
  const [duplicateBackfill, setDuplicateBackfill] = useState<DuplicateBackfillStatus | null>(null);
  const [isBackfillSubmitting, setIsBackfillSubmitting] = useState(false);
  const [forceResync, setForceResync] = useState(false);
  const [fetchError, setFetchError] = useState(false);
  const [settingsTab, setSettingsTab] = useState<'general' | 'ai' | 'camera' | 'cloud'>('general');
  const { activeTab } = useAppStore();
  const fetchCloudStats = async () => {
    try {
      const data = await apiFetchJson<Stats>('/api/sync/stats');
      setStats(data);
    } catch (e) {
      console.error("Failed to fetch sync stats", e);
    }
  };

  const fetchBackfillStatus = async () => {
    try {
      const data = await apiFetchJson<DuplicateBackfillStatus>(
        '/api/captures/duplicate-tags/backfill/status',
      );
      setDuplicateBackfill(data);
    } catch (e) {
      console.error("Failed to fetch duplicate backfill status", e);
    }
  };

  const fetchData = async () => {
    setFetchError(false);
    try {
      const [configData, modelsData] = await Promise.all([
        apiFetchJson<Config>('/api/config'),
        apiFetchJson<{ models: ModelOption[] }>('/api/models'),
      ]);
      
      // Ensure defaults for missing sections
      if (!configData.uploader) configData.uploader = { enabled: true, mode: 'realtime', batch_schedule: 'hourly', daily_time: '00:00' };
      if (!configData.baggage_detection) {
        configData.baggage_detection = {
          enabled: false,
          show_boxes: true,
          confidence_threshold: 0.25,
          model_path: '',
        };
      }

      let models = modelsData.models || [];
      const currentPath = configData.inference?.model_path || "";
      const normalizedCurrent = normalizePath(currentPath);

      const exactMatch = models.find((m) => normalizePath(m.path) === normalizedCurrent);
      if (exactMatch) {
        // Canonicalize to scanned absolute path so selection/Used marker stays consistent.
        configData.inference.model_path = exactMatch.path;
      } else if (currentPath) {
        const basename = currentPath.replace(/\\/g, "/").split("/").filter(Boolean).pop()?.toLowerCase();
        const folderMatch = basename
          ? models.find((m) => m.folder_name.toLowerCase() === basename)
          : undefined;

        if (folderMatch) {
          configData.inference.model_path = folderMatch.path;
        } else {
        const customName = currentPath
          .replace(/\\/g, "/")
          .split("/")
          .filter(Boolean)
          .pop() || "custom_model";
        models = [
          {
            path: currentPath,
            folder_name: customName,
            model_name: null,
            description: configData.model_metadata?.description || null,
            date: configData.model_metadata?.date || null,
          },
          ...models,
        ];
        }
      }
      
      setConfig(configData);
      setModelOptions(models);
      fetchCloudStats();
      fetchBackfillStatus();
    } catch {
      console.error("Failed to fetch settings data");
      setFetchError(true);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  useEffect(() => {
    if (activeTab === 'settings' && !config && !loading) {
      fetchData();
    }
  }, [activeTab, config, loading]);
  useEffect(() => {
    if (!duplicateBackfill?.is_running) return;
    const timer = setInterval(fetchBackfillStatus, 3000);
    return () => clearInterval(timer);
  }, [duplicateBackfill?.is_running]);

  const handleSave = async () => {
    if (!config) return;
    setLoading(true);
    try {
      const payload = { ...config } as Partial<Config>;
      delete payload.middleware_configured;
      const res = await fetch(buildApiUrl('/api/config'), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        setMsg(t('settings.saved'));
        setTimeout(() => setMsg(""), 3000);
      } else {
        setMsg(t('settings.saveError'));
      }
    } catch {
      setMsg(t('settings.saveError'));
    } finally {
      setLoading(false);
    }
  };

  const handleRetryFailed = async () => {
    setIsRetrying(true);
    try {
      await fetch(buildApiUrl('/api/sync/retry'), { method: "POST" });
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('settings.cloud.toastRetryScheduled') } }));
      setTimeout(fetchCloudStats, 500);
    } catch (e) {
      console.error(e);
    } finally {
      setIsRetrying(false);
    }
  };

  const startDuplicateBackfill = async () => {
    setIsBackfillSubmitting(true);
    try {
      await fetch(buildApiUrl('/api/captures/duplicate-tags/backfill/start'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force_resync: forceResync }),
      });
      await fetchBackfillStatus();
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('settings.backfill.toastStarted') } }));
    } catch (e) {
      console.error(e);
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('settings.backfill.toastStartFailed') } }));
    } finally {
      setIsBackfillSubmitting(false);
    }
  };

  const cancelDuplicateBackfill = async () => {
    setIsBackfillSubmitting(true);
    try {
      await fetch(buildApiUrl('/api/captures/duplicate-tags/backfill/cancel'), {
        method: 'POST',
      });
      await fetchBackfillStatus();
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('settings.backfill.toastCancelRequested') } }));
    } catch (e) {
      console.error(e);
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('settings.backfill.toastCancelFailed') } }));
    } finally {
      setIsBackfillSubmitting(false);
    }
  };

  const updateSection = (
    section: keyof Config,
    key: string,
    value: string | boolean | number
  ) => {
    if (!config) return;
    setConfig({
      ...config,
      [section]: {
        ...((config[section] as Record<string, unknown>) || {}),
        [key]: value,
      },
    });
  };

  if (!config) return (
    <div className="h-full flex flex-col items-center justify-center bg-sidebar gap-4">
      {fetchError ? (
        <>
          <p className="text-sm text-gray-500">{t('settings.loadError')}</p>
          <button
            type="button"
            onClick={fetchData}
            className="px-4 py-2 bg-accent text-white rounded-lg text-sm font-semibold hover:bg-red-700 transition-colors"
          >
            {t('common.retry')}
          </button>
        </>
      ) : (
        <RefreshCw className="animate-spin text-accent" size={32} />
      )}
    </div>
  );

  return (
    <div className="p-8 h-full bg-sidebar overflow-y-auto custom-scrollbar font-sans">
      <div className="max-w-4xl mx-auto">
        <div className="flex flex-wrap gap-4 justify-between items-center mb-10">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 bg-sidebar rounded-2xl shadow-sm border border-border flex items-center justify-center text-accent">
              <SettingsIcon size={24} />
            </div>
            <h1 className="text-3xl font-bold text-text">{t('settings.title')}</h1>
          </div>
          <button 
            onClick={handleSave}
            disabled={loading}
            className="flex items-center gap-2 bg-accent text-white px-8 py-2.5 rounded-xl font-bold shadow-lg shadow-red-100 hover:bg-red-700 disabled:opacity-50 transition-all active:scale-95"
          >
            {loading ? <RefreshCw className="animate-spin" size={18} /> : <Save size={18} />}
            {t('common.saveChanges')}
          </button>
        </div>

        {msg && (
          <div className="bg-green-50 border border-green-100 text-green-700 px-6 py-4 rounded-2xl mb-8 animate-in fade-in slide-in-from-top-2 flex items-center gap-3 font-normal">
            <AlertCircle size={20} /> {msg}
          </div>
        )}

        {/* Tab Navigation */}
        <div className="flex items-center gap-2 border-b border-border mb-8 overflow-x-auto overflow-y-hidden no-scrollbar">
          <button
            type="button"
            onClick={() => setSettingsTab('general')}
            className={`flex items-center gap-2.5 px-6 py-3 text-sm font-bold border-b-2 transition-all -mb-px whitespace-nowrap ${
              settingsTab === 'general'
                ? 'border-accent text-accent bg-red-50/50 rounded-t-xl'
                : 'border-transparent text-muted hover:text-text hover:border-gray-300'
            }`}
          >
            <SettingsIcon size={18} />
            {t('settings.tabs.general')}
          </button>
          <button
            type="button"
            onClick={() => setSettingsTab('ai')}
            className={`flex items-center gap-2.5 px-6 py-3 text-sm font-bold border-b-2 transition-all -mb-px whitespace-nowrap ${
              settingsTab === 'ai'
                ? 'border-accent text-accent bg-red-50/50 rounded-t-xl'
                : 'border-transparent text-muted hover:text-text hover:border-gray-300'
            }`}
          >
            <Cpu size={18} />
            {t('settings.tabs.ai')}
          </button>
          <button
            type="button"
            onClick={() => setSettingsTab('camera')}
            className={`flex items-center gap-2.5 px-6 py-3 text-sm font-bold border-b-2 transition-all -mb-px whitespace-nowrap ${
              settingsTab === 'camera'
                ? 'border-accent text-accent bg-red-50/50 rounded-t-xl'
                : 'border-transparent text-muted hover:text-text hover:border-gray-300'
            }`}
          >
            <Camera size={18} />
            {t('settings.tabs.camera')}
          </button>
          <button
            type="button"
            onClick={() => setSettingsTab('cloud')}
            className={`flex items-center gap-2.5 px-6 py-3 text-sm font-bold border-b-2 transition-all -mb-px whitespace-nowrap ${
              settingsTab === 'cloud'
                ? 'border-accent text-accent bg-red-50/50 rounded-t-xl'
                : 'border-transparent text-muted hover:text-text hover:border-gray-300'
            }`}
          >
            <Cloud size={18} />
            {t('settings.tabs.cloud')}
          </button>
        </div>

        <div className="space-y-8 pb-20">
          {settingsTab === 'general' && (
            <>
              <DeviceInfoSection config={config} updateSection={updateSection} />
              <div className="bg-white rounded-2xl border border-border shadow-sm p-6">
                <h3 className="text-lg font-bold text-text mb-2">
                  {t('settings.controls.title')}
                </h3>
                <p className="text-sm text-gray-500 mb-4">
                  {t('settings.controls.description')}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    if (typeof window !== 'undefined' && window.ipcRenderer?.send) {
                      window.ipcRenderer.send('restart-app');
                    } else {
                      window.location.reload();
                    }
                  }}
                  className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-800 text-sm font-semibold transition-colors active:scale-95 border border-gray-200"
                >
                  <RotateCcw size={16} />
                  {t('settings.controls.restart')}
                </button>
              </div>
            </>
          )}

          {settingsTab === 'ai' && (
            <>
              <InferenceSection
                config={config}
                modelOptions={modelOptions}
                updateSection={updateSection}
              />
              <BaggageSection config={config} updateSection={updateSection} />
              <TrackingSection config={config} updateSection={updateSection} />
            </>
          )}

          {settingsTab === 'camera' && (
            <CameraSection config={config} updateSection={updateSection} />
          )}

          {settingsTab === 'cloud' && (
            <>
              <CloudIntegrationSection
                config={config}
                stats={stats}
                isRetrying={isRetrying}
                onRetryFailed={handleRetryFailed}
                updateSection={updateSection}
              />

              <div className="bg-white rounded-2xl border border-border shadow-sm p-6">
                <h3 className="text-lg font-bold text-text mb-2">
                  {t('settings.backfill.title')}
                </h3>
                <p className="text-sm text-gray-500 mb-4">
                  {t('settings.backfill.description')}
                </p>

                <label className="inline-flex items-center gap-2 text-sm text-gray-700 mb-4">
                  <input
                    type="checkbox"
                    checked={forceResync}
                    onChange={(e) => setForceResync(e.target.checked)}
                    disabled={duplicateBackfill?.is_running}
                  />
                  {t('settings.backfill.forceResync')}
                </label>

                <div className="flex flex-wrap items-center gap-2 mb-4">
                  <button
                    type="button"
                    onClick={startDuplicateBackfill}
                    disabled={isBackfillSubmitting || duplicateBackfill?.is_running}
                    className="px-4 py-2 rounded-lg bg-accent text-white text-sm font-semibold hover:bg-red-700 disabled:opacity-60"
                  >
                    {t('settings.backfill.start')}
                  </button>
                  <button
                    type="button"
                    onClick={cancelDuplicateBackfill}
                    disabled={isBackfillSubmitting || !duplicateBackfill?.is_running}
                    className="px-4 py-2 rounded-lg border border-gray-200 text-gray-700 text-sm font-semibold hover:bg-gray-50 disabled:opacity-60"
                  >
                    {t('common.cancel')}
                  </button>
                  <button
                    type="button"
                    onClick={startDuplicateBackfill}
                    disabled={
                      isBackfillSubmitting ||
                      duplicateBackfill?.is_running ||
                      (duplicateBackfill?.status !== 'failed' &&
                        duplicateBackfill?.status !== 'cancelled')
                    }
                    className="px-4 py-2 rounded-lg border border-gray-200 text-gray-700 text-sm font-semibold hover:bg-gray-50 disabled:opacity-60"
                  >
                    {t('common.retry')}
                  </button>
                </div>

                <div className="text-sm text-gray-600 space-y-1">
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.status')}
                    </span>{' '}
                    {duplicateBackfill?.status || 'idle'}
                  </p>
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.range')}
                    </span>{' '}
                    {t('settings.backfill.rangeValue', {
                      start: duplicateBackfill?.range_start || '-',
                      end: duplicateBackfill?.range_end || '-',
                    })}
                  </p>
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.currentChunk')}
                    </span>{' '}
                    {t('settings.backfill.currentChunkValue', {
                      from: duplicateBackfill?.cursor_from || '-',
                      to: duplicateBackfill?.cursor_to || '-',
                    })}
                  </p>
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.updated')}
                    </span>{' '}
                    {duplicateBackfill?.updated_count_total ?? 0}
                  </p>
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.matched')}
                    </span>{' '}
                    {duplicateBackfill?.matched_count_total ?? 0}
                  </p>
                  <p>
                    <span className="font-semibold">
                      {t('settings.backfill.processedChunks')}
                    </span>{' '}
                    {duplicateBackfill?.processed_chunks ?? 0}
                  </p>
                  {duplicateBackfill?.last_error && (
                    <p className="text-red-600">
                      <span className="font-semibold">
                        {t('settings.backfill.lastError')}
                      </span>{' '}
                      {duplicateBackfill.last_error}
                    </p>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
