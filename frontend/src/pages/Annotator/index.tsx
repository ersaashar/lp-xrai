import React, { useState, useEffect, useCallback } from 'react';
import { useAppStore } from '../../stores/useAppStore';
import { ImageList } from './components/ImageList';
import { Toolbar } from './components/Toolbar';
import { CanvasArea } from './components/CanvasArea';
import { AnnotationList } from './components/AnnotationList';
import { Tool, Annotation, ImageFile } from './types';
import { DEFAULT_CLASSES } from './constants';
import { buildApiUrl } from '../../lib/api';
import { useT } from '../../i18n/useT';

export default function Annotator() {
  const { annotatorImages, activeTab } = useAppStore();
  const t = useT();
  const [images, setImages] = useState<ImageFile[]>([]);
  const [currentImgIdx, setCurrentImgIdx] = useState(0);
  const [tool, setTool] = useState<Tool>('select');
  const [lastTool, setLastTool] = useState<Tool>('select');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [stageScale, setStageScale] = useState(1);
  const [stagePos, setStagePos] = useState({ x: 0, y: 0 });

  useEffect(() => {
    if (annotatorImages && annotatorImages.length > 0) {
      setImages(annotatorImages);
      setCurrentImgIdx(0);
    }
  }, [annotatorImages]);

  const currentImage = images[currentImgIdx];

  const updateCurrentAnnotations = useCallback((newAnns: Annotation[]) => {
    setImages(prev => {
      const next = [...prev];
      if (next[currentImgIdx]) {
        next[currentImgIdx] = { ...next[currentImgIdx], annotations: newAnns };
      }
      return next;
    });
  }, [currentImgIdx]);

  const handleImageLoad = useCallback((w: number, h: number) => {
    setImages(prev => {
      const img = prev[currentImgIdx];
      if (!img || (img.width === w && img.height === h)) return prev;
      
      const next = [...prev];
      const updatedImg = { ...img, width: w, height: h };
      
      updatedImg.annotations = img.annotations.map(ann => {
        if (ann.normalized) {
          return {
            ...ann,
            normalized: false,
            x: ann.x * w,
            y: ann.y * h,
            width: (ann.width || 0) * w,
            height: (ann.height || 0) * h,
            points: ann.points?.map((p, i) => i % 2 === 0 ? p * w : p * h)
          };
        }
        return ann;
      });
      
      next[currentImgIdx] = updatedImg;
      return next;
    });
  }, [currentImgIdx]);

  const handleSave = async () => {
    if (!currentImage || !currentImage.width || !currentImage.height) return;
    
    // Final check for normalization back to backend format
    const detections = currentImage.annotations.map(ann => {
      if (ann.type === 'rectangle') {
        return {
          bbox: [
            ann.x / currentImage.width!,
            ann.y / currentImage.height!,
            ann.width / currentImage.width!,
            ann.height / currentImage.height!
          ],
          class: ann.label || 'object',
          confidence: 1.1 // keep track of manual annotation image
        };
      }
      // OBB/Polygon mapping if needed...
      return null;
    }).filter(Boolean);

    try {
      const res = await fetch(buildApiUrl('/api/captures/metadata'), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ids: [parseInt(currentImage.id)],
          detections
        })
      });
      
      if (res.ok) {
        window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('annotator.saveToast') } }));
      }
    } catch (e) {
      console.error("Save failed", e);
    }
  };

  // Keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLTextAreaElement) return;
      if (activeTab !== 'annotator') return;
      
      if (e.code === 'Space') {
        if (tool !== 'pan') {
          e.preventDefault();
          setLastTool(tool);
          setTool('pan');
        }
      }
      
      if (e.key === 'v') setTool('select');
      if (e.key === 'r') setTool('rectangle');
      if (e.key === 'p') setTool('pen');
      
      if (e.key === 'Backspace' || e.key === 'Delete') {
        if (selectedId && currentImage) {
          updateCurrentAnnotations(currentImage.annotations.filter(a => a.id !== selectedId));
          setSelectedId(null);
        }
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        setTool(lastTool);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('keyup', handleKeyUp);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('keyup', handleKeyUp);
    };
  }, [tool, lastTool, selectedId, currentImage, updateCurrentAnnotations, activeTab]);

  if (!currentImage) {
    return (
      <div className="h-full flex flex-col items-center justify-center bg-gray-50 text-gray-400 font-medium animate-in fade-in duration-500">
        <div className="w-16 h-16 bg-white rounded-2xl shadow-sm border border-border flex items-center justify-center mb-4">
           <img src="liolio-512x512.png" className="w-10 h-10 grayscale opacity-20" alt={t('annotator.logoAlt')} />
        </div>
        <p className="text-sm">{t('annotator.noImages')}</p>
        <p className="text-[10px] uppercase tracking-widest mt-2">{t('annotator.noImagesHint')}</p>
      </div>
    );
  }

  return (
    <div className="h-full flex bg-[#f8fafc] overflow-hidden">
      <ImageList images={images} currentImgIdx={currentImgIdx} onSelect={setCurrentImgIdx} />
      
      <div className="flex-1 flex flex-col min-w-0">
        <Toolbar 
          tool={tool} 
          setTool={setTool} 
          scale={stageScale} 
          onZoomIn={() => setStageScale(s => Math.min(s * 1.25, 10))}
          onZoomOut={() => setStageScale(s => Math.max(s / 1.25, 0.05))}
          onSave={handleSave}
        />
        
        <CanvasArea 
          tool={tool}
          imageUrl={currentImage.url}
          annotations={currentImage.annotations}
          selectedId={selectedId}
          stageScale={stageScale}
          stagePos={stagePos}
          onUpdateAnnotations={updateCurrentAnnotations}
          onSelect={setSelectedId}
          onStageChange={(pos, scale) => { setStagePos(pos); setStageScale(scale); }}
          onImageLoad={handleImageLoad}
        />
      </div>

      <AnnotationList 
        annotations={currentImage.annotations}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onDelete={(id) => {
          updateCurrentAnnotations(currentImage.annotations.filter(a => a.id !== id));
          if (selectedId === id) setSelectedId(null);
        }}
        onUpdateLabel={(id, label) => {
          const fill = DEFAULT_CLASSES.find(c => c.name === label)?.color || '#ef4444';
          updateCurrentAnnotations(currentImage.annotations.map(a => a.id === id ? { ...a, label, fill } : a));
        }}
      />
    </div>
  );
}
