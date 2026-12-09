import { Camera } from 'lucide-react';
import { useT } from '../../../i18n/useT';

interface FloatingControlsProps {
  wsConnected: boolean;
  onCapture: () => void;
  onCaptureSanggah: () => void;
}

export function FloatingControls({
  wsConnected,
  onCapture,
  onCaptureSanggah,
}: FloatingControlsProps) {
  const t = useT();
  return (
    <div className="absolute bottom-6 left-1/2 -translate-x-1/2 z-10 flex items-center gap-3 px-4 py-2 rounded-xl bg-white/75 backdrop-blur-md border border-gray-400/20 shadow-lg pointer-events-auto">
      <button
        type="button"
        onClick={onCapture}
        disabled={!wsConnected}
        className="flex items-center gap-2 bg-red-700 hover:bg-danger text-white px-4 py-2 rounded-lg text-sm font-semibold shadow-md active:scale-95 transition-all disabled:opacity-50 disabled:cursor-not-allowed select-none border border-gray-300/25"
      >
        <Camera size={18} />
        <span>{t('livePredict.capture')}</span>
      </button>
      <button
        type="button"
        onClick={onCaptureSanggah}
        disabled={!wsConnected}
        className="flex items-center gap-2 bg-yellow-600 hover:bg-yellow-500 text-white px-4 py-2 rounded-lg text-sm font-semibold shadow-md active:scale-95 transition-all disabled:opacity-50 disabled:cursor-not-allowed select-none border border-gray-300/25"
      >
        <Camera size={18} />
        <span>{t('livePredict.sanggah')}</span>
      </button>
    </div>
  );
}
