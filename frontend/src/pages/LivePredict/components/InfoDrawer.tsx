import { useEffect, useState } from 'react';
import { X, UserCircle, Edit3, ShieldCheck, ShieldAlert, Cpu, Tag } from 'lucide-react';
import { DeviceInfo } from '../types';
import { useT } from '../../../i18n/useT';

interface InfoDrawerProps {
  open: boolean;
  onClose: () => void;
  deviceInfo: DeviceInfo | null;
  picName: string | null;
  authDisabled: boolean;
  onEditPic: () => void;
}

export function InfoDrawer({
  open,
  onClose,
  deviceInfo,
  picName,
  authDisabled,
  onEditPic,
}: InfoDrawerProps) {
  const t = useT();
  const [appVersion, setAppVersion] = useState<string>('dev');

  useEffect(() => {
    let cancelled = false;
    const fetchVersion = async () => {
      try {
        if (typeof window !== 'undefined' && window.electron?.getVersion) {
          const v = await window.electron.getVersion();
          if (!cancelled && v) setAppVersion(`v${v}`);
        } else if (typeof window !== 'undefined' && window.ipcRenderer?.invoke) {
          const v = await window.ipcRenderer.invoke('get-app-version');
          if (!cancelled && typeof v === 'string') setAppVersion(`v${v}`);
        }
      } catch {
        if (!cancelled) setAppVersion('dev');
      }
    };
    fetchVersion();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      {/* Backdrop overlay for quick dismissal */}
      {open && (
        <div
          className="absolute inset-0 bg-black/40 z-20 backdrop-blur-[1px] transition-opacity"
          onClick={onClose}
        />
      )}

      <aside
        className={`absolute top-0 right-0 h-full w-80 z-30 bg-white/95 backdrop-blur-md border-l border-border shadow-2xl flex flex-col text-slate-800 transform transition-transform duration-200 ease-in-out select-none ${
          open ? 'translate-x-0' : 'translate-x-full invisible pointer-events-none'
        }`}
        aria-hidden={!open}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <h2 className="text-sm font-bold tracking-wider uppercase text-slate-800">
            {t('livePredict.systemDetails')}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
            title={t('common.close')}
          >
            <X size={18} />
          </button>
        </div>

        {/* Content sections */}
        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {/* Operator / PIC */}
          <div>
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 block mb-2">
              {t('livePredict.operatorPic')}
            </span>
            <div className="flex items-center justify-between p-3 rounded-xl bg-slate-50 border border-slate-200/80">
              <div className="flex items-center gap-3 min-w-0">
                <UserCircle size={22} className={picName ? 'text-accent' : 'text-slate-400'} />
                <div className="min-w-0">
                  <p className="text-sm font-semibold truncate text-slate-900">
                    {picName || t('livePredict.unassigned')}
                  </p>
                  <p className="text-xs text-slate-500">{t('livePredict.currentSession')}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onEditPic();
                }}
                className="p-2 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/60 transition-colors shrink-0"
                title={t('livePredict.changePic')}
              >
                <Edit3 size={16} />
              </button>
            </div>
          </div>

          {/* Machine Info */}
          <div>
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 block mb-2">
              {t('livePredict.machineIdentification')}
            </span>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 space-y-3">
              <div className="flex items-center gap-2.5">
                <Cpu size={16} className="text-slate-400 shrink-0" />
                <div className="min-w-0 flex-1 flex items-center justify-between">
                  <span className="text-xs text-slate-500">{t('livePredict.hub')}</span>
                  <span className="text-xs font-semibold text-slate-800 uppercase truncate">
                    {deviceInfo?.hub_name || t('common.unknown')}
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2.5 pt-2 border-t border-slate-200/60">
                <Tag size={16} className="text-slate-400 shrink-0" />
                <div className="min-w-0 flex-1 flex items-center justify-between">
                  <span className="text-xs text-slate-500">{t('livePredict.machineId')}</span>
                  <span className="text-xs font-semibold text-slate-800 uppercase truncate">
                    {deviceInfo?.machine_id || t('common.unknown')}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Authentication Mode */}
          <div>
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 block mb-2">
              {t('livePredict.authentication')}
            </span>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                {authDisabled ? (
                  <ShieldAlert size={18} className="text-amber-500" />
                ) : (
                  <ShieldCheck size={18} className="text-emerald-500" />
                )}
                <span className="text-xs text-slate-700">{t('livePredict.authMode')}</span>
              </div>
              <span
                className={`px-2.5 py-0.5 rounded-full text-xs font-bold uppercase tracking-wider ${
                  authDisabled
                    ? 'border border-amber-300 bg-amber-50 text-amber-700'
                    : 'border border-emerald-300 bg-emerald-50 text-emerald-700'
                }`}
              >
                {authDisabled ? t('livePredict.authDisabled') : t('livePredict.authOnline')}
              </span>
            </div>
          </div>

          {/* App Version */}
          <div>
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 block mb-2">
              {t('livePredict.softwareVersion')}
            </span>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 flex items-center justify-between">
              <span className="text-xs text-slate-500">{t('livePredict.build')}</span>
              <span className="text-xs font-mono font-medium text-slate-800">{appVersion}</span>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
}
