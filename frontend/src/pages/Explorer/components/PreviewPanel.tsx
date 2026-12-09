import React, { useRef, useEffect } from 'react';
import { FileImage, Layers } from 'lucide-react';
import { Capture, Detection } from '../types';
import { normalizePathSegments } from '../utils';
import { buildApiUrl } from '../../../lib/api';
import { useT } from '../../../i18n/useT';
import { translateDetectionClass } from '../../../i18n/detectionLabels';

interface PreviewPanelProps {
  selectedItems: Capture[];
  onUpdateMetadata: (updates: { validity?: 'valid' | 'invalid' | null }) => void;
  onOpenAnnotator: () => void;
}

export const PreviewPanel: React.FC<PreviewPanelProps> = ({ 
  selectedItems, onUpdateMetadata, onOpenAnnotator 
}) => {
  const t = useT();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const mainSelectedItem = selectedItems.length > 0 ? selectedItems[selectedItems.length - 1] : null;

  useEffect(() => {
    if (!mainSelectedItem || !canvasRef.current) return;
    const item = mainSelectedItem;
    if (typeof item.image_path !== 'string' || !item.image_path.trim()) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    const img = new Image();
    
    // Construct safe URL for the image
    const safePath = normalizePathSegments(item.image_path);
    if (!safePath) return;
    img.src = `${buildApiUrl('/api/captures/image')}/${safePath}`;
    
    img.onload = () => {
        canvas.width = img.width;
        canvas.height = img.height;
        ctx?.drawImage(img, 0, 0);
        if (item.detections) {
            item.detections.forEach((det: Detection) => {
                 const [x, y, w, h] = det.bbox; // Normalized or absolute? Let's assume normalized if < 1
                 const isNorm = x <= 1 && y <= 1 && w <= 1 && h <= 1;
                 
                 const px = isNorm ? x * canvas.width : x;
                 const py = isNorm ? y * canvas.height : y;
                 const pw = isNorm ? w * canvas.width : w;
                 const ph = isNorm ? h * canvas.height : h;

                 ctx!.strokeStyle = '#ef4444';
                 ctx!.lineWidth = 3;
                 ctx!.strokeRect(px, py, pw, ph);
                 
                 ctx!.fillStyle = '#ef4444';
                 const classLabel = translateDetectionClass(det.class, t);
                 const label = `${classLabel} ${(det.confidence * 100).toFixed(0)}%`;
                 ctx!.fillRect(px, py - 24, ctx!.measureText(label).width + 10, 24);
                 ctx!.fillStyle = 'white';
                 ctx!.font = 'bold 14px Arial, sans-serif';
                 ctx!.fillText(label, px + 5, py - 7);
            });
        }
    };
  }, [mainSelectedItem, t]);

  if (selectedItems.length === 0) {
    return (
      <div className="text-gray-300 flex flex-col items-center">
        <FileImage size={64} strokeWidth={1} />
        <p className="mt-4 font-medium">{t('explorer.selectItems')}</p>
      </div>
    );
  }

  if (selectedItems.length > 1) {
    return (
      <div className="flex flex-col items-center justify-center w-full h-full text-center">
        <Layers size={48} className="mb-4 text-blue-500 opacity-50" />
        <h2 className="text-2xl font-bold text-gray-800">
          {t('explorer.itemsSelected', { count: selectedItems.length })}
        </h2>
        <p className="text-gray-500 mb-8 font-normal">{t('explorer.bulkHint')}</p>
        
        <div className="flex flex-col gap-3 w-64">
              {selectedItems.every(i => i.source === 'capture' && i.type === 'auto') && (
                <>
                  <button 
                    onClick={() => onUpdateMetadata({ validity: 'valid' })}
                    className="bg-green-600 text-white py-2 rounded-lg font-bold hover:bg-green-700 transition-colors"
                  >
                    {t('explorer.markAllValid')}
                  </button>
                  <button 
                    onClick={() => onUpdateMetadata({ validity: 'invalid' })}
                    className="bg-red-600 text-white py-2 rounded-lg font-bold hover:bg-red-700 transition-colors"
                  >
                    {t('explorer.markAllInvalid')}
                  </button>
                </>
              )}
              <button 
                onClick={onOpenAnnotator}
                className="bg-accent text-white py-2 rounded-lg font-bold hover:bg-red-800 transition-colors mt-4"
              >
                {t('explorer.openInLabeling', {
                  count: selectedItems.filter(i => 'image_path' in i).length,
                })}
              </button>
        </div>
      </div>
    );
  }
  if (!mainSelectedItem) return null;

  // Single Item View
  return (
    <div className="w-full h-full flex flex-col items-center justify-center p-4">
          <div className="relative border border-gray-200 shadow-2xl rounded-xl overflow-hidden bg-black max-h-[75%]">
            <canvas ref={canvasRef} className="max-w-full max-h-full object-contain" />
          </div>
          <div className="mt-8 flex gap-4 w-full justify-center">
            <button 
                onClick={onOpenAnnotator}
                className="bg-accent text-white px-6 py-2 rounded-lg font-bold shadow-md hover:bg-red-800 transition-all active:scale-95"
            >
                {t('explorer.editInLabeling')}
            </button>
            
            {/* Validity control - ONLY for auto captures */}
            {mainSelectedItem.type === 'auto' && mainSelectedItem.source === 'capture' ? (
              <div className="bg-gray-50 px-4 py-2 rounded-lg border border-gray-200">
                <span className="block text-xs font-semibold text-gray-400 uppercase tracking-wider">{t('explorer.validity')}</span>
                <select 
                    className="bg-transparent font-bold text-sm text-gray-700 outline-none"
                    value={mainSelectedItem.suspect_validity || ''}
                    onChange={(e) => onUpdateMetadata({ validity: e.target.value as 'valid' | 'invalid' | null })}
                >
                    <option value="valid">{t('common.valid')}</option>
                    <option value="invalid">{t('common.invalid')}</option>
                </select>
              </div>
            ) : (
              <div className="bg-green-50 px-4 py-2 rounded-lg border border-green-100 flex flex-col justify-center">
                <span className="block text-xs font-semibold text-green-400 uppercase leading-none mb-1 tracking-wider">{t('common.status')}</span>
                <span className="font-bold text-sm text-green-700 leading-none capitalize">
                  {mainSelectedItem.source === 'baggage'
                    ? t('detection.baggage')
                    : t('explorer.validType', { type: mainSelectedItem.type })}
                </span>
              </div>
            )}
          </div>
    </div>
  );
};
