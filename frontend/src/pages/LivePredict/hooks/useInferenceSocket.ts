import { useCallback, useEffect, useRef, useState } from 'react';
import { buildWsUrl, getLocalToken } from '../../../lib/api';
import { InferenceDetection, InferenceSocketPayload } from '../types';

export function useInferenceSocket(setBackendConnected: (connected: boolean) => void) {
  const wsRef = useRef<WebSocket | null>(null);
  const detectionsRef = useRef<InferenceDetection[]>([]);
  const baggageDetectionsRef = useRef<InferenceDetection[]>([]);
  const showBaggageBoxesRef = useRef<boolean>(true);
  const lineXRef = useRef(0.5);
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;

    const connect = async () => {
      const token = await getLocalToken();
      if (cancelled) return;
      ws = new WebSocket(buildWsUrl('/ws/inference', token));

      ws.onopen = () => {
        setWsConnected(true);
        setBackendConnected(true);
      };

      ws.onclose = () => {
        setWsConnected(false);
        timeoutId = setTimeout(connect, 3000);
      };

      ws.onmessage = (event) => {
        try {
          const data: InferenceSocketPayload = JSON.parse(event.data);
          if (data.type === 'notification' && data.message) {
            const toastEvent = new CustomEvent('show-toast', {
              detail: { message: data.message },
            });
            window.dispatchEvent(toastEvent);
          }

          if (data.detections) {
            detectionsRef.current = data.detections;
            if (typeof data.line_x === 'number') {
              lineXRef.current = data.line_x;
            }
          }
          if (data.baggage_detections) {
            baggageDetectionsRef.current = data.baggage_detections;
          }
          if (typeof data.show_baggage_boxes === 'boolean') {
            showBaggageBoxesRef.current = data.show_baggage_boxes;
          }
        } catch (err) {
          console.error('Parse error', err);
        }
      };

      wsRef.current = ws;
    };

    connect();
    return () => {
      cancelled = true;
      if (ws) ws.close();
      setWsConnected(false);
      clearTimeout(timeoutId);
    };
  }, [setBackendConnected]);

  const sendCapture = useCallback((command: 'capture' | 'capture_sanggah') => {
    wsRef.current?.send(JSON.stringify({ command }));
  }, []);

  return {
    wsConnected,
    detectionsRef,
    baggageDetectionsRef,
    showBaggageBoxesRef,
    lineXRef,
    sendCapture,
  };
}
