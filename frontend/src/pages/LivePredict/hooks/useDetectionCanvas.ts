import { RefObject, useCallback, useEffect } from 'react';
import { InferenceDetection } from '../types';
import { useT } from '../../../i18n/useT';
import { translateDetectionClass } from '../../../i18n/detectionLabels';

export function useDetectionCanvas(
  canvasRef: RefObject<HTMLCanvasElement | null>,
  detectionsRef: RefObject<InferenceDetection[] | null>,
  lineXRef: RefObject<number | null>,
  baggageDetectionsRef?: RefObject<InferenceDetection[] | null>,
  showBaggageBoxesRef?: RefObject<boolean | null>
) {
  const t = useT();
  const drawFrame = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const lineX = lineXRef.current ?? 0.5;
    const lx = lineX * canvas.width;
    ctx.beginPath();
    ctx.moveTo(lx, 0);
    ctx.lineTo(lx, canvas.height);
    ctx.strokeStyle = '#a6adb380';
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 5]);
    ctx.stroke();
    ctx.setLineDash([]);

    // 1. Draw Baggage Detections (Cyan: #06b6d4)
    if (showBaggageBoxesRef?.current !== false) {
      const baggageDetections = baggageDetectionsRef?.current ?? [];
      baggageDetections.forEach((det) => {
        const [x, y, w, h] = det.bbox;
        const px = x * canvas.width;
        const py = y * canvas.height;
        const pw = w * canvas.width;
        const ph = h * canvas.height;

        ctx.strokeStyle = '#06b6d4';
        ctx.lineWidth = 2.5;
        ctx.strokeRect(px, py, pw, ph);

        const baggageLabel = t('detection.baggage') || 'Baggage';
        const label = `ID:${det.track_id} ${baggageLabel} ${(det.confidence * 100).toFixed(0)}%`;
        ctx.font = 'bold 12px Arial, sans-serif';
        const textWidth = ctx.measureText(label).width;
        ctx.fillStyle = '#06b6d4';
        ctx.fillRect(px, py - 24, textWidth + 10, 24);
        ctx.fillStyle = '#000000';
        ctx.fillText(label, px + 4, py - 6);
      });
    }

    // 2. Draw Threat Detections (Red: #ef4444)
    const detections = detectionsRef.current ?? [];
    detections.forEach((det) => {
      const [x, y, w, h] = det.bbox;
      const px = x * canvas.width;
      const py = y * canvas.height;
      const pw = w * canvas.width;
      const ph = h * canvas.height;

      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 3;
      ctx.strokeRect(px, py, pw, ph);

      ctx.fillStyle = '#ef4444';
      const displayClass =
        det.confidence < 0.7
          ? t('detection.suspect')
          : translateDetectionClass(det.class, t);
      const label = `ID:${det.track_id} ${displayClass} ${(det.confidence * 100).toFixed(0)}%`;
      ctx.fillRect(px, py - 24, ctx.measureText(label).width + 10, 24);
      ctx.fillStyle = 'white';
      ctx.font = 'bold 12px Arial, sans-serif';
      ctx.fillText(label, px + 4, py - 6);
    });
  }, [canvasRef, detectionsRef, lineXRef, baggageDetectionsRef, showBaggageBoxesRef, t]);

  useEffect(() => {
    let animationId = 0;
    const loop = () => {
      drawFrame();
      animationId = requestAnimationFrame(loop);
    };
    animationId = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(animationId);
  }, [drawFrame]);
}
