import React from 'react';
import { Camera } from 'lucide-react';
import { Config } from '../types';
import { useT } from '../../../i18n/useT';

interface CameraSectionProps {
  config: Config;
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const CameraSection: React.FC<CameraSectionProps> = ({ config, updateSection }) => {
  const t = useT();
  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="w-10 h-10 rounded-xl bg-red-50 text-accent flex items-center justify-center">
          <Camera size={20} />
        </div>
        <h2 className="text-xl font-bold text-text">{t('settings.camera.title')}</h2>
      </div>

      <div className="space-y-6">
        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.camera.source')}</label>
          <p className="text-xs font-normal text-muted mb-2">{t('settings.camera.sourceHint')}</p>
          <input 
            type="text" 
            value={config.camera?.source || ""} 
            onChange={(e) => updateSection('camera', 'source', e.target.value)}
            className="w-full bg-gray-50 border border-border p-3 rounded-xl text-sm text-text font-normal outline-none focus:ring-2 focus:ring-accent/10"
          />
        </div>
        <div className="flex items-center justify-between pt-2">
          <div>
            <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.camera.snapshot')}</label>
            <p className="text-xs font-normal text-muted mt-0.5">{t('settings.camera.snapshotHint')}</p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input 
              type="checkbox" 
              checked={config.snapshot?.enabled} 
              onChange={(e) => updateSection('snapshot', 'enabled', e.target.checked)} 
              className="sr-only peer" 
            />
            <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-sidebar after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-accent"></div>
          </label>
        </div>
      </div>
    </div>
  );
};
