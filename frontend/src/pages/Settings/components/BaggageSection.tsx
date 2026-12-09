import React from 'react';
import { Luggage, CheckCircle2, XCircle } from 'lucide-react';
import { Config } from '../types';
import { useT } from '../../../i18n/useT';

interface BaggageSectionProps {
  config: Config;
  updateSection: (section: keyof Config, key: string, value: string | boolean | number) => void;
}

export const BaggageSection: React.FC<BaggageSectionProps> = ({ config, updateSection }) => {
  const t = useT();
  const baggage = config.baggage_detection || {
    enabled: true,
    show_boxes: false,
    confidence_threshold: 0.25,
  };

  const isEnabled = Boolean(baggage.enabled);
  const showBoxes = Boolean(baggage.show_boxes);
  const confThres = baggage.confidence_threshold ?? 0.25;
  const trimImage = baggage.trim_image ?? true;
  const trimPadding = baggage.trim_padding ?? 0;
  return (
    <div className="bg-sidebar p-8 rounded-3xl border border-border shadow-sm">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-50 text-cyan-600 flex items-center justify-center">
            <Luggage size={20} />
          </div>
          <div>
            <h2 className="text-xl font-bold text-text">{t('settings.baggage.title')}</h2>
            <p className="text-xs text-muted">{t('settings.baggage.description')}</p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
              isEnabled
                ? 'bg-cyan-50 text-cyan-700 border border-cyan-200'
                : 'bg-gray-100 text-gray-500 border border-gray-200'
            }`}
          >
            {isEnabled ? (
              <>
                <CheckCircle2 size={13} className="text-cyan-600" />
                {t('settings.baggage.active')}
              </>
            ) : (
              <>
                <XCircle size={13} className="text-gray-400" />
                {t('settings.baggage.inactive')}
              </>
            )}
          </span>
          <span className="text-[11px] font-mono text-muted bg-gray-100 px-2.5 py-1 rounded-lg border border-border">
            OpenVINO INT8 @ 512x512
          </span>
        </div>
      </div>

      <div className="space-y-6">
        {/* Enable Toggle */}
        <div className="flex items-center justify-between p-4 bg-gray-50 rounded-2xl border border-border">
          <div className="space-y-0.5">
            <label className="text-sm font-bold text-text cursor-pointer" htmlFor="baggage-enabled-toggle">
              {t('settings.baggage.enable')}
            </label>
            <p className="text-xs text-muted">
              {t('settings.baggage.enableHint')}
            </p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              id="baggage-enabled-toggle"
              type="checkbox"
              checked={isEnabled}
              onChange={(e) => updateSection('baggage_detection', 'enabled', e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-cyan-500"></div>
          </label>
        </div>

        {/* Show Boxes Toggle */}
        <div className="flex items-center justify-between p-4 bg-gray-50 rounded-2xl border border-border">
          <div className="space-y-0.5">
            <label className="text-sm font-bold text-text cursor-pointer" htmlFor="baggage-boxes-toggle">
              {t('settings.baggage.showBoxes')}
            </label>
            <p className="text-xs text-muted">
              {t('settings.baggage.showBoxesHint')}
            </p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              id="baggage-boxes-toggle"
              type="checkbox"
              checked={showBoxes}
              onChange={(e) => updateSection('baggage_detection', 'show_boxes', e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-cyan-500"></div>
          </label>
        </div>

        {/* Confidence Threshold Slider */}
        <div className="space-y-3 p-4 bg-gray-50 rounded-2xl border border-border">
          <div className="flex justify-between items-end">
            <div>
              <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
                {t('settings.baggage.confidence', {
                  value: Math.round(confThres * 100),
                })}
              </label>
              <p className="text-xs text-muted mt-0.5">
                {t('settings.baggage.confidenceHint')}
              </p>
            </div>
            <span className="text-sm font-bold text-cyan-600 font-mono">
              {Math.round(confThres * 100)}%
            </span>
          </div>
          <input
            type="range"
            min="0.05"
            max="0.95"
            step="0.05"
            value={confThres}
            onChange={(e) =>
              updateSection('baggage_detection', 'confidence_threshold', parseFloat(e.target.value))
            }
            className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-cyan-500"
          />
          <div className="flex justify-between text-xs font-semibold text-gray-400">
            <span>5%</span>
            <span>50%</span>
            <span>95%</span>
          </div>
        </div>

        {/* Trim Baggage Image Toggle */}
        <div className="flex items-center justify-between p-4 bg-gray-50 rounded-2xl border border-border">
          <div className="space-y-0.5">
            <label className="text-sm font-bold text-text cursor-pointer" htmlFor="baggage-trim-toggle">
              {t('settings.baggage.trimImage')}
            </label>
            <p className="text-xs text-muted">
              {t('settings.baggage.trimImageHint')}
            </p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              id="baggage-trim-toggle"
              type="checkbox"
              checked={trimImage}
              onChange={(e) => updateSection('baggage_detection', 'trim_image', e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-cyan-500"></div>
          </label>
        </div>

        {/* Trim Padding Slider */}
        {trimImage && (
          <div className="space-y-3 p-4 bg-gray-50 rounded-2xl border border-border">
            <div className="flex justify-between items-end">
              <div>
                <label className="text-[11px] font-semibold text-muted uppercase tracking-wider">
                  {t('settings.baggage.trimPadding', {
                    value: trimPadding,
                  })}
                </label>
                <p className="text-xs text-muted mt-0.5">
                  {t('settings.baggage.trimPaddingHint')}
                </p>
              </div>
              <span className="text-sm font-bold text-cyan-600 font-mono">
                {trimPadding}px
              </span>
            </div>
            <input
              type="range"
              min="0"
              max="40"
              step="5"
              value={trimPadding}
              onChange={(e) =>
                updateSection('baggage_detection', 'trim_padding', parseInt(e.target.value, 10))
              }
              className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-cyan-500"
            />
            <div className="flex justify-between text-xs font-semibold text-gray-400">
              <span>0px (Exact)</span>
              <span>20px</span>
              <span>40px</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
