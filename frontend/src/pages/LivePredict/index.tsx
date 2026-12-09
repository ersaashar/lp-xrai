import { useState, useCallback, useRef } from 'react';
import { useAppStore } from '../../stores/useAppStore';
import { buildApiUrl } from '../../lib/api';
import { LivePredictHeader } from './components/LivePredictHeader';
import { FloatingControls } from './components/FloatingControls';
import { InfoDrawer } from './components/InfoDrawer';
import { useDeviceInfo } from './hooks/useDeviceInfo';
import { useInferenceSocket } from './hooks/useInferenceSocket';
import { useDetectionCanvas } from './hooks/useDetectionCanvas';
import { useT } from '../../i18n/useT';

export function LivePredict() {
  const { setBackendConnected, picName, setIsEditingPic, authMode } = useAppStore();
  const t = useT();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const deviceInfo = useDeviceInfo();
  const {
    wsConnected,
    detectionsRef,
    baggageDetectionsRef,
    showBaggageBoxesRef,
    lineXRef,
    sendCapture,
  } = useInferenceSocket(setBackendConnected);
  useDetectionCanvas(
    canvasRef,
    detectionsRef,
    lineXRef,
    baggageDetectionsRef,
    showBaggageBoxesRef
  );

  const handleCapture = useCallback(() => {
    sendCapture('capture');
  }, [sendCapture]);

  const handleCaptureSanggah = useCallback(() => {
    sendCapture('capture_sanggah');
  }, [sendCapture]);

  return (
    <div className="h-full w-full relative overflow-hidden bg-background select-none">
      {/* Camera Viewport Area */}
      <div className="w-full h-full p-3">
        <div
          className="relative w-full h-full flex items-center justify-center"
          style={{ containerType: 'size' }}
        >
          <div
            className="relative bg-black shadow-xl overflow-hidden rounded-2xl border border-border"
            style={{
              width: 'min(100cqw, calc(100cqh * 16 / 9))',
              aspectRatio: '16 / 9',
            }}
          >
            <img
              src={buildApiUrl('/video_feed')}
              className="absolute inset-0 w-full h-full object-fill"
              alt={t('livePredict.feedAlt')}
            />

            <canvas
              ref={canvasRef}
              width={1280}
              height={720}
              className="absolute inset-0 w-full h-full pointer-events-none"
            />

            {/* Floating Header */}
            <LivePredictHeader
              wsConnected={wsConnected}
              picName={picName}
              onOpenDrawer={() => setDrawerOpen(true)}
            />

            {/* Floating Controls Inside Video Box */}
            <FloatingControls
              wsConnected={wsConnected}
              onCapture={handleCapture}
              onCaptureSanggah={handleCaptureSanggah}
            />
          </div>
        </div>
      </div>

      {/* Info Drawer */}
      <InfoDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        deviceInfo={deviceInfo}
        picName={picName}
        authDisabled={authMode === 'disabled'}
        onEditPic={() => setIsEditingPic(true)}
      />
    </div>
  );
}
