import React from 'react';
import { Cpu } from 'lucide-react';
import { Config, ModelOption } from '../types';
import { useT } from '../../../i18n/useT';

const normalizePath = (p: string) =>
  p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

interface InferenceSectionProps {
  config: Config;
  modelOptions: ModelOption[];
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const InferenceSection: React.FC<InferenceSectionProps> = ({ config, modelOptions, updateSection }) => {
  const t = useT();
  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="w-10 h-10 rounded-xl bg-red-50 text-accent flex items-center justify-center">
          <Cpu size={20} />
        </div>
        <h2 className="text-xl font-bold text-text">{t('settings.inference.title')}</h2>
      </div>

      <div className="space-y-8">
        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">{t('settings.inference.modelSelection')}</label>
          <select
            value={config.inference?.model_path || ""}
            onChange={(e) => updateSection('inference', 'model_path', e.target.value)}
            className="w-full bg-gray-100 border border-border p-3 rounded-xl text-sm text-text outline-none focus:ring-2 focus:ring-red-100 focus:border-accent"
          >
            {modelOptions.length === 0 && (
              <option value="">{t('settings.inference.noModels')}</option>
            )}
            {modelOptions.map((model) => (
              <option key={model.path} value={model.path}>
                {model.model_name || model.folder_name}
                {normalizePath(model.path) === normalizePath(config.inference?.model_path || "")
                  ? ` ${t('settings.inference.used')}`
                  : ""}
              </option>
            ))}
          </select>
          <p className="text-xs text-muted break-all">
            {config.inference?.model_path || "-"}
          </p>
        </div>

        <div className="space-y-1.5">
          <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
            {t('settings.inference.processor')}
          </label>
          <select
            value={config.inference?.processor || "auto"}
            onChange={(e) => updateSection('inference', 'processor', e.target.value)}
            className="w-full bg-gray-100 border border-border p-3 rounded-xl text-sm text-text outline-none focus:ring-2 focus:ring-red-100 focus:border-accent"
          >
            <option value="auto">{t('settings.inference.processorAuto')}</option>
            <option value="gpu">{t('settings.inference.processorGpu')}</option>
            <option value="cpu">{t('settings.inference.processorCpu')}</option>
          </select>
        </div>

        <div className="grid grid-cols-2 gap-10">
          <div className="space-y-4">
            <div className="flex justify-between items-end">
              <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
                {t('settings.inference.maxFps', { value: config.inference?.fps_limit ?? '' })}
              </label>
            </div>
            <input 
              type="range" min="1" max="10" step="1"
              value={config.inference?.fps_limit}
              onChange={(e) => updateSection('inference', 'fps_limit', parseInt(e.target.value))}
              className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-accent"
            />
          </div>
          <div className="space-y-4">
            <div className="flex justify-between items-end">
              <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
                {t('settings.inference.confidence', {
                  value: config.inference?.confidence_threshold ?? '',
                })}
              </label>
            </div>
            <input 
              type="range" min="0.1" max="0.95" step="0.05"
              value={config.inference?.confidence_threshold}
              onChange={(e) => updateSection('inference', 'confidence_threshold', parseFloat(e.target.value))}
              className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-accent"
            />
          </div>
        </div>
      </div>
    </div>
  );
};
