import { Info, UserCircle } from 'lucide-react';
import { useT } from '../../../i18n/useT';

interface LivePredictHeaderProps {
  wsConnected: boolean;
  picName: string | null;
  onOpenDrawer: () => void;
}

export function LivePredictHeader({ wsConnected, picName, onOpenDrawer }: LivePredictHeaderProps) {
  const t = useT();
  return (
    <header className="absolute top-0 left-0 right-0 z-10 flex items-center justify-between px-6 py-4 pointer-events-none">
      {/* Live / Connection Status */}
      <div className="flex items-center gap-2.5 bg-white/90 backdrop-blur-md px-3.5 py-1.5 rounded-full border border-gray-200/90 shadow-sm pointer-events-auto">
        <div
          className={`w-2.5 h-2.5 rounded-full shrink-0 ${
            wsConnected
              ? 'bg-emerald-500 animate-pulse shadow-[0_0_8px_rgba(16,185,129,0.6)]'
              : 'bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.6)]'
          }`}
        />
        <span className="text-xs font-bold tracking-wider text-slate-800 select-none whitespace-nowrap">
          {wsConnected ? t('livePredict.live') : t('livePredict.disconnected')}
        </span>
        <span
          aria-hidden="true"
          className="hidden sm:block w-px h-3.5 bg-gray-300 shrink-0"
        />
        <div className="hidden sm:flex items-center gap-1.5 min-w-0 text-slate-600">
          <UserCircle size={14} className="shrink-0" />
          <span
            className="text-xs font-semibold truncate max-w-[10rem]"
            title={picName || t('livePredict.unassigned')}
          >
            {picName || t('livePredict.unassigned')}
          </span>
        </div>
      </div>

      {/* Info Drawer Toggle Button */}
      <button
        type="button"
        onClick={onOpenDrawer}
        className="pointer-events-auto flex items-center justify-center w-9 h-9 rounded-full bg-white/90 hover:bg-white active:scale-95 text-slate-800 hover:text-slate-950 backdrop-blur-md border border-gray-300/90 shadow-sm transition-all"
        title={t('livePredict.details')}
        aria-label={t('livePredict.details')}
      >
        <Info size={18} />
      </button>
    </header>
  );
}
