import React from 'react';
import { Cloud, RefreshCw } from 'lucide-react';
import { clsx } from 'clsx';
import { Config, Stats } from '../types';
import { useT } from '../../../i18n/useT';

interface CloudIntegrationSectionProps {
  config: Config;
  stats: Stats | null;
  isRetrying: boolean;
  onRetryFailed: () => void;
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const CloudIntegrationSection: React.FC<CloudIntegrationSectionProps> = ({ 
  config, stats, isRetrying, onRetryFailed, updateSection 
}) => {
  const t = useT();
  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="w-10 h-10 rounded-xl bg-red-50 text-accent flex items-center justify-center">
          <Cloud size={20} />
        </div>
        <h2 className="text-xl font-bold text-text">{t('settings.cloud.title')}</h2>
      </div>

      <div className="space-y-6">
        <p
          role="status"
          className={clsx(
            "text-sm font-normal",
            config.middleware_configured ? "text-text" : "text-muted"
          )}
        >
          {config.middleware_configured
            ? t('settings.cloud.environmentConfigured')
            : t('settings.cloud.environmentMissing')}
        </p>

        <div className="pt-4 space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.cloud.enableUpload')}</label>
              <p className="text-xs font-normal text-muted mt-0.5">{t('settings.cloud.syncHint')}</p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input 
                type="checkbox" 
                checked={config.uploader?.enabled} 
                onChange={(e) => updateSection('uploader', 'enabled', e.target.checked)} 
                className="sr-only peer" 
              />
              <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-sidebar after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-accent"></div>
            </label>
          </div>

          <div className="space-y-4">
            <div className="p-4 bg-gray-50 rounded-2xl flex items-center justify-between">
               <span className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.cloud.uploadMode')}</span>
               <div className="flex bg-sidebar p-1 rounded-xl border border-gray-200">
                  <button 
                    onClick={() => updateSection('uploader', 'mode', 'realtime')}
                    className={clsx("px-4 py-1.5 rounded-lg text-[11px] font-semibold uppercase transition-all", 
                      config.uploader?.mode === 'realtime' ? "bg-blue-50 text-blue-600 shadow-sm" : "text-muted hover:text-gray-600")}
                  >{t('settings.cloud.realtime')}</button>
                  <button 
                    onClick={() => updateSection('uploader', 'mode', 'batch')}
                    className={clsx("px-4 py-1.5 rounded-lg text-[11px] font-semibold uppercase transition-all", 
                      config.uploader?.mode === 'batch' ? "bg-blue-50 text-blue-600 shadow-sm" : "text-muted hover:text-gray-600")}
                  >{t('settings.cloud.batchSchedule')}</button>
               </div>
            </div>

            {/* Sync Stats & Retry */}
            {stats && (
              <div className="grid grid-cols-2 gap-4 animate-in fade-in slide-in-from-top-2">
                <div className="px-4 py-3 bg-gray-50/50 rounded-2xl border border-border flex flex-col">
                   <span className="text-[9px] font-bold text-muted uppercase tracking-widest leading-none mb-1.5">{t('settings.cloud.pendingSync')}</span>
                   <span className="text-lg font-bold text-text leading-none">{t('common.items', { count: stats.pending_sync_count })}</span>
                </div>
                <div className="px-4 py-3 bg-red-50/30 rounded-2xl border border-red-100/50 flex flex-col relative group">
                   <span className="text-[9px] font-bold text-danger uppercase tracking-widest leading-none mb-1.5 opacity-70">{t('settings.cloud.failedSync')}</span>
                   <div className="flex items-center justify-between">
                      <span className="text-lg font-bold text-danger leading-none">{stats.failed_sync_count}</span>
                      <button 
                        onClick={onRetryFailed}
                        disabled={isRetrying || stats.failed_sync_count === 0}
                        title={t('settings.cloud.retryUploads')}
                        className="p-1.5 bg-white rounded-lg shadow-sm border border-border hover:text-accent transition-all active:scale-90 disabled:opacity-30"
                      >
                        <RefreshCw size={14} className={isRetrying ? "animate-spin" : ""} />
                      </button>
                   </div>
                </div>
              </div>
            )}
          </div>

          {config.uploader?.mode === 'batch' && (
            <div className="pl-1 space-y-4 animate-in fade-in slide-in-from-top-2 border-l-2 border-gray-100 ml-4 pl-6">
              <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.cloud.batchSettings')}</label>
              <div className="flex items-center gap-6">
                <label className="flex items-center gap-2 cursor-pointer group">
                  <div className={clsx("w-4 h-4 rounded-full border flex items-center justify-center transition-all", config.uploader?.batch_schedule === 'hourly' ? "border-accent bg-accent" : "border-gray-300 group-hover:border-accent")}>
                    {config.uploader?.batch_schedule === 'hourly' && <div className="w-1.5 h-1.5 bg-sidebar rounded-full" />}
                  </div>
                  <input type="radio" name="batch_schedule" value="hourly" checked={config.uploader?.batch_schedule === 'hourly'} onChange={() => updateSection('uploader', 'batch_schedule', 'hourly')} className="hidden" />
                  <span className={clsx("text-sm font-semibold transition-colors", config.uploader?.batch_schedule === 'hourly' ? "text-text" : "text-muted group-hover:text-gray-600")}>{t('settings.cloud.hourly')}</span>
                </label>
                
                <label className="flex items-center gap-2 cursor-pointer group">
                  <div className={clsx("w-4 h-4 rounded-full border flex items-center justify-center transition-all", config.uploader?.batch_schedule === 'daily' ? "border-accent bg-accent" : "border-gray-300 group-hover:border-accent")}>
                     {config.uploader?.batch_schedule === 'daily' && <div className="w-1.5 h-1.5 bg-sidebar rounded-full" />}
                  </div>
                  <input type="radio" name="batch_schedule" value="daily" checked={config.uploader?.batch_schedule === 'daily'} onChange={() => updateSection('uploader', 'batch_schedule', 'daily')} className="hidden" />
                  <span className={clsx("text-sm font-semibold transition-colors", config.uploader?.batch_schedule === 'daily' ? "text-text" : "text-muted group-hover:text-gray-600")}>{t('settings.cloud.daily')}</span>
                </label>
              </div>

              {config.uploader?.batch_schedule === 'daily' && (
                <div className="space-y-1.5 animate-in fade-in slide-in-from-left-2 pt-2">
                   <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.cloud.selectTime')}</label>
                   <input 
                     type="time" 
                     value={config.uploader?.daily_time || "08:00"}
                     onChange={(e) => updateSection('uploader', 'daily_time', e.target.value)}
                     className="bg-sidebar border border-border p-2 rounded-xl font-semibold text-text outline-none focus:ring-2 focus:ring-accent/10 block w-32 shadow-sm"
                   />
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
