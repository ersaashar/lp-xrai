import React, { useEffect, useState } from 'react';
import { Smartphone, DownloadCloud, RefreshCw, BellRing } from 'lucide-react';
import { Config } from '../types';
import { useAppStore } from '../../../stores/useAppStore';
import { useT } from '../../../i18n/useT';

interface DeviceInfoSectionProps {
  config: Config;
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const DeviceInfoSection: React.FC<DeviceInfoSectionProps> = ({ config, updateSection }) => {
  const { updateInfo } = useAppStore();
  const t = useT();
  const [currentVersion, setCurrentVersion] = useState<string>('...');

  useEffect(() => {
    if (window.electron?.getVersion) {
      window.electron.getVersion().then(setCurrentVersion);
    } else {
      setCurrentVersion('3.1.0');
    }
  }, []);

  const handleCheckUpdate = () => {
    window.ipcRenderer?.send('check-for-updates');
  };

  const handleInstallUpdate = () => {
    window.ipcRenderer?.send('install-update');
  };

  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex flex-wrap gap-4 items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-red-50 text-accent flex items-center justify-center">
            <Smartphone size={20} />
          </div>
          <h2 className="text-xl font-bold text-text">{t('settings.device.title')}</h2>
        </div>
        
        {/* Auto Update Integration */}
        {window.ipcRenderer && <div className="flex flex-col items-end gap-2">
           {updateInfo.ready ? (
             <div className="flex flex-col gap-2 p-3 rounded-xl border bg-blue-50 border-blue-100 min-w-[200px]">
                <div className="flex items-center justify-between gap-4">
                    <div className="flex items-center gap-2">
                        <BellRing size={16} className="text-blue-600 animate-bounce" />
                        <div className="flex flex-col">
                           <span className="text-[10px] font-bold uppercase tracking-tight text-gray-400 leading-none mb-1">
                             {t('settings.device.updateReady')}
                           </span>
                           <span className="text-xs font-bold text-text leading-none">{updateInfo.version}</span>
                        </div>
                    </div>
                    <button 
                      onClick={handleInstallUpdate}
                      className="bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded-lg text-[10px] font-bold uppercase transition-all active:scale-95"
                    >
                      {t('settings.device.install')}
                    </button>
                </div>
             </div>
           ) : updateInfo.checking ? (
             <div className="flex items-center gap-2 px-4 py-2 rounded-xl border bg-gray-50 border-gray-100">
                <RefreshCw size={14} className="text-gray-400 animate-spin" />
                <span className="text-[10px] font-bold uppercase tracking-tight text-gray-400">{t('settings.device.checking')}</span>
             </div>
           ) : updateInfo.available ? (
             <div className={`flex flex-col gap-2 p-3 rounded-xl border ${updateInfo.ready ? 'bg-blue-50 border-blue-100' : 'bg-gray-50 border-gray-100'} min-w-[200px]`}>
                <div className="flex items-center justify-between gap-4">
                    <div className="flex items-center gap-2">
                        <RefreshCw size={16} className="text-gray-400 animate-spin" />
                        <div className="flex flex-col">
                           <span className="text-[10px] font-bold uppercase tracking-tight text-gray-400 leading-none mb-1">
                             {t('settings.device.downloading')}
                           </span>
                           <span className="text-xs font-bold text-text leading-none">{updateInfo.version}</span>
                        </div>
                    </div>
                </div>
                
                {/* Progress Bar */}
                <div className="space-y-1">
                  <div className="w-full bg-gray-200 h-1 rounded-full overflow-hidden">
                     <div 
                       className="bg-blue-500 h-full transition-all duration-300" 
                       style={{ width: `${updateInfo.progress}%` }} 
                     />
                  </div>
                  <div className="text-[9px] font-bold text-gray-400 text-right uppercase tracking-tighter">
                    {t('settings.device.complete', { progress: updateInfo.progress })}
                  </div>
                </div>
             </div>
           ) : (
             <button 
               onClick={handleCheckUpdate}
               className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-wider text-gray-400 hover:text-accent transition-colors"
             >
               <DownloadCloud size={14} /> {t('settings.device.checkForUpdates')}
             </button>
           )}
        </div>}
      </div>

      <label className="flex min-h-[44px] items-center justify-between gap-4 mb-6 cursor-pointer">
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-text">{t('settings.device.autoUpdates')}</span>
          <span className="block text-xs text-muted mt-1">{t('settings.device.autoUpdatesDescription')}</span>
        </span>
        <span className="relative inline-flex shrink-0 items-center">
          <input type="checkbox" checked={config.updates.auto_check}
            onChange={(e) => updateSection('updates', 'auto_check', e.target.checked)}
            className="sr-only peer" />
          <span className="w-11 h-6 bg-gray-200 rounded-full peer-focus-visible:ring-2 peer-focus-visible:ring-accent peer-focus-visible:ring-offset-2 peer-checked:bg-accent after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-sidebar after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-transform peer-checked:after:translate-x-full" />
        </span>
      </label>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-8">
        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.device.hubName')}</label>
          <input 
            type="text" 
            value={config.device_info?.hub_name || ""} 
            onChange={(e) => updateSection('device_info', 'hub_name', e.target.value)}
            className="w-full bg-gray-50 border border-border p-3 rounded-xl outline-none focus:ring-2 focus:ring-accent/10 text-sm text-text font-normal"
          />
        </div>
        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.device.machineId')}</label>
          <input 
            type="text" 
            value={config.device_info?.machine_id || ""} 
            onChange={(e) => updateSection('device_info', 'machine_id', e.target.value)}
            className="w-full bg-gray-50 border border-border p-3 rounded-xl outline-none focus:ring-2 focus:ring-accent/10 text-sm text-text font-normal"
          />
        </div>
      </div>

      {/* Version Information */}
      <div className="pt-6 border-t border-border flex items-center justify-between text-muted">
         <div className="flex items-center gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-widest">{t('settings.device.appVersion', { version: currentVersion })}</span>
         </div>
      </div>
    </div>
  );
};
