import React from 'react';
import { Target } from 'lucide-react';
import { Config } from '../types';
import { useT } from '../../../i18n/useT';

interface TrackingSectionProps {
  config: Config;
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const TrackingSection: React.FC<TrackingSectionProps> = ({ config, updateSection }) => {
  const t = useT();
  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="w-10 h-10 rounded-xl bg-red-50 text-accent flex items-center justify-center">
          <Target size={20} />
        </div>
        <h2 className="text-xl font-bold text-text">{t('settings.tracking.title')}</h2>
      </div>

      <div className="space-y-6">
        <div className="space-y-4">
          <div className="flex justify-between items-end">
            <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
              {t('settings.tracking.linePosition', {
                value: Math.round((config.tracking?.line_position || 0.5) * 100),
              })}
            </label>
          </div>
          <input 
            type="range" min="0.1" max="0.9" step="0.05"
            value={config.tracking?.line_position || 0.5}
            onChange={(e) => updateSection('tracking', 'line_position', parseFloat(e.target.value))}
            className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-accent"
          />
          <div className="flex justify-between text-xs font-semibold text-gray-300 uppercase tracking-tighter">
            <span>{t('settings.tracking.left')}</span>
            <span>{t('settings.tracking.center')}</span>
            <span>{t('settings.tracking.right')}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
