import React, { Component, ErrorInfo, ReactNode, useEffect, useMemo, useState } from 'react';
import { RefreshCw, MousePointer2, FolderSearch } from 'lucide-react';
import { useAppStore } from '../../stores/useAppStore';
import { Capture, CaptureSource, Detection } from './types';
import { buildTree, getFileName, normalizePathSegments } from './utils';
import { FileTree } from './components/FileTree';
import { PreviewPanel } from './components/PreviewPanel';
import { DEFAULT_CLASSES } from '../Annotator/constants';
import { apiFetchJson, buildApiUrl } from '../../lib/api';
import { translate } from '../../i18n';
import { useT } from '../../i18n/useT';

const EXPLORER_CAPTURE_TIMEOUT_MS = 30000;

type ExplorerContextMenuItem =
  | Capture
  | { isFolder: boolean; path: string; name: string };

interface ExplorerBoundaryProps {
  children: ReactNode;
  onRetry: () => void;
}

interface ExplorerBoundaryState {
  hasError: boolean;
  error: Error | null;
}

class ExplorerBoundary extends Component<
  ExplorerBoundaryProps,
  ExplorerBoundaryState
> {
  state: ExplorerBoundaryState = {
    hasError: false,
    error: null,
  };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('Explorer crashed:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      const locale = useAppStore.getState().locale;
      return (
        <div className="h-full flex items-center justify-center p-8 bg-sidebar">
          <div className="w-full max-w-xl rounded-2xl border border-red-200 bg-white shadow-sm p-6">
            <h2 className="text-2xl font-bold text-red-700 mb-2">
              {translate(locale, 'explorer.boundaryTitle')}
            </h2>
            <p className="text-sm text-gray-600 mb-4">
              {translate(locale, 'explorer.boundaryDetail')}
            </p>
            <div className="rounded-xl bg-red-50 border border-red-100 p-4 mb-4">
              <p className="text-xs font-semibold uppercase tracking-widest text-red-400 mb-2">
                {translate(locale, 'explorer.debug')}
              </p>
              <p className="font-mono text-xs text-red-900 break-words">
                {this.state.error?.toString() ||
                  translate(locale, 'explorer.unknownError')}
              </p>
            </div>
            <div className="flex gap-3">
              <button
                onClick={this.props.onRetry}
                className="px-4 py-2 rounded-lg bg-red-600 text-white text-sm font-semibold hover:bg-red-700 transition-colors"
              >
                {translate(locale, 'explorer.retryExplorer')}
              </button>
              <button
                onClick={() => window.location.reload()}
                className="px-4 py-2 rounded-lg border border-gray-200 text-sm font-semibold text-gray-700 hover:bg-gray-50 transition-colors"
              >
                {translate(locale, 'errorBoundary.reload')}
              </button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

function sanitizeCaptures(items: unknown[], source: CaptureSource): Capture[] {
  return items.filter((item): item is Capture => {
    if (!item || typeof item !== 'object') return false;
    const capture = item as Partial<Capture>;
    return typeof capture.id === 'number';
  }).map((item) => ({
    ...(item as Capture),
    source,
    image_path: typeof item.image_path === 'string' ? item.image_path : '',
    detections: Array.isArray(item.detections) ? item.detections : [],
    type: typeof item.type === 'string' ? item.type : 'manual',
    timestamp: typeof item.timestamp === 'string' ? item.timestamp : '',
  }));
}


function ExplorerInner() {
  const { setActiveTab, setAnnotatorImages } = useAppStore();
  const t = useT();
  
  const [captures, setCaptures] = useState<Capture[]>([]);
  
  // Multi-selection state
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [selectionMode, setSelectionMode] = useState(false);
  const [lastSelectedId, setLastSelectedId] = useState<number | null>(null);
  const [contextMenu, setContextMenu] = useState<{x: number, y: number, item: ExplorerContextMenuItem | null} | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const fetchData = async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [captureData, baggageData] = await Promise.all([
        apiFetchJson<Capture[]>(
          '/api/captures',
          undefined,
          EXPLORER_CAPTURE_TIMEOUT_MS,
        ),
        apiFetchJson<Capture[]>(
          '/api/baggage',
          undefined,
          EXPLORER_CAPTURE_TIMEOUT_MS,
        ).catch(() => [] as Capture[]),
      ]);
      const merged: Capture[] = [
        ...sanitizeCaptures(
          Array.isArray(captureData) ? captureData : [],
          'capture',
        ),
        ...sanitizeCaptures(
          Array.isArray(baggageData) ? baggageData : [],
          'baggage',
        ).map((item) => ({ ...item, id: -item.id })),
      ].sort((a, b) => b.timestamp.localeCompare(a.timestamp));
      setCaptures(merged);
      setLoadError(null);
    } catch (e) {
      console.error("Failed to fetch explorer data", e);
      setLoadError(e instanceof Error ? e.message : t('explorer.loadFailed'));
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    setSelectedIds([]);
    setSelectionMode(false);
  }, []);

  const treeData = useMemo(() => buildTree(captures), [captures]);

  const selectedItems = useMemo(
    () => captures.filter(item => selectedIds.includes(item.id)),
    [selectedIds, captures]
  );

  const handleSelect = (item: Capture, multi: boolean, range: boolean) => {
    const source = captures;
    
    if (range && lastSelectedId !== null) {
      const lastIndex = source.findIndex(i => i.id === lastSelectedId);
      const currentIndex = source.findIndex(i => i.id === item.id);
      if (lastIndex !== -1 && currentIndex !== -1) {
        const start = Math.min(lastIndex, currentIndex);
        const end = Math.max(lastIndex, currentIndex);
        const idsInRange = source.slice(start, end + 1).map(i => i.id);
        
        setSelectedIds(prev => {
          const set = new Set([...prev, ...idsInRange]);
          return Array.from(set);
        });
        setLastSelectedId(item.id);
        return;
      }
    }

    if (multi || selectionMode) {
      setSelectedIds(prev => {
        const exists = prev.includes(item.id);
        if (exists) {
          return prev.filter(id => id !== item.id);
        }
        return [...prev, item.id];
      });
    } else {
      setSelectedIds([item.id]);
    }
    
    setLastSelectedId(item.id);
  };

  const handleContextMenu = (
    e: React.MouseEvent,
    item: ExplorerContextMenuItem,
  ) => {
    e.preventDefault();
    setContextMenu({ x: e.clientX, y: e.clientY, item });
  };

  const handleRightClickSelect = () => {
    if (contextMenu?.item && !('isFolder' in contextMenu.item)) {
      setSelectionMode(true);
      const itemId = contextMenu.item.id;
      setSelectedIds(prev => prev.includes(itemId) ? prev : [...prev, itemId]);
      setLastSelectedId(itemId);
    }
    setContextMenu(null);
  };

  const handleRevealInExplorer = () => {
    if (contextMenu?.item) {
      const item = contextMenu.item;
      let filePath = '';
      
      if ('isFolder' in item) {
          filePath = item.path;
      } else {
          filePath = item.image_path;
      }

      if (window.ipcRenderer) {
        window.ipcRenderer.send('reveal-file', filePath);
      }
    }
    setContextMenu(null);
  };

  useEffect(() => {
    const closeMenu = () => setContextMenu(null);
    window.addEventListener('click', closeMenu);
    return () => window.removeEventListener('click', closeMenu);
  }, []);

  const handleUpdateMetadata = async (updates: { validity?: 'valid' | 'invalid' | null }) => {
    const ids = selectedItems
      .filter((item) => item.source === 'capture')
      .map((item) => item.id);
    if (ids.length === 0) return;
    if (updates.validity) {
      setCaptures(prev => prev.map(c => ids.includes(c.id) ? { ...c, suspect_validity: updates.validity } : c));
    }

    try {
      await fetch(buildApiUrl('/api/captures/metadata'), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids, ...updates })
      });
      fetchData();
      window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: t('explorer.toastMetadataUpdated') } }));
    } catch (e) {
      console.error("Failed to update metadata", e);
      fetchData();
    }
  };

  const handleOpenInAnnotator = () => {
    const capturesToAnnotate = selectedItems.filter((i): i is Capture => {
      return 'image_path' in i && typeof (i as Capture).image_path === 'string' && (i as Capture).image_path.trim().length > 0;
    });
    if (capturesToAnnotate.length === 0) return;

    const imagesToAnnotate = capturesToAnnotate.map(item => ({
      id: item.id.toString(),
      url: `${buildApiUrl('/api/captures/image')}/${normalizePathSegments(item.image_path)}`,
      name: getFileName(item.image_path, t('common.untitled')),
      annotations: item.detections?.map((det: Detection, idx: number) => ({
        id: `det-${item.id}-${idx}`,
        type: 'rectangle' as const,
        x: det.bbox[0],
        y: det.bbox[1],
        width: det.bbox[2],
        height: det.bbox[3],
        normalized: true,
        label: det.class,
        fill: DEFAULT_CLASSES.find(c => c.name === det.class)?.color || '#ef4444',
        rotation: 0
      })) || []
    }));

    setAnnotatorImages(imagesToAnnotate);
    setActiveTab('annotator');
  };

  const handleRefresh = async () => {
    if (isRefreshing) return;
    setIsRefreshing(true);
    try {
      try {
        const result = await apiFetchJson<{
          status: string;
          updated_count?: number;
          matched_count?: number;
        }>('/api/captures/duplicate-tags/sync', { method: 'POST' }, 15000);
        const updated = result.updated_count ?? 0;
        const matched = result.matched_count ?? 0;
        window.dispatchEvent(new CustomEvent('show-toast', {
          detail: {
            message: t('explorer.toastDuplicateRefreshed', { updated, matched }),
          }
        }));
      } catch (e) {
        console.error("Failed to sync duplicate tags", e);
        window.dispatchEvent(new CustomEvent('show-toast', {
          detail: { message: t('explorer.toastDuplicateFailed') }
        }));
      }
      await fetchData();
    } finally {
      setIsRefreshing(false);
    }
  };

  const isFolderSelected = contextMenu?.item && 'isFolder' in contextMenu.item;

  if (loadError && captures.length === 0) {
    return (
      <div className="h-full flex items-center justify-center p-8 bg-sidebar">
        <div className="w-full max-w-xl rounded-2xl border border-amber-200 bg-white shadow-sm p-6">
          <h2 className="text-2xl font-bold text-amber-700 mb-2">
            {t('explorer.loadErrorTitle')}
          </h2>
          <p className="text-sm text-gray-600 mb-4">
            {t('explorer.loadErrorDetail')}
          </p>
          <div className="rounded-xl bg-amber-50 border border-amber-100 p-4 mb-4">
            <p className="text-xs font-semibold uppercase tracking-widest text-amber-500 mb-2">
              {t('explorer.debug')}
            </p>
            <p className="font-mono text-xs text-amber-900 break-words">
              {loadError}
            </p>
          </div>
          <button
            onClick={fetchData}
            className="px-4 py-2 rounded-lg bg-amber-600 text-white text-sm font-semibold hover:bg-amber-700 transition-colors"
          >
            {t('explorer.retryLoad')}
          </button>
        </div>
      </div>
    );
  }

  return (
    <ExplorerBoundary onRetry={fetchData}>
      <div className="h-full flex flex-col p-6 bg-sidebar relative overflow-hidden">
      {isLoading && (
        <div className="absolute inset-0 z-40 flex items-center justify-center bg-sidebar/70 backdrop-blur-[1px]">
          <div className="flex flex-col items-center gap-3 rounded-2xl border border-white/60 bg-white/90 px-6 py-5 shadow-xl">
            <div className="h-10 w-10 rounded-full border-4 border-amber-200 border-t-amber-600 animate-spin" />
            <p className="text-sm font-semibold text-gray-700">{t('explorer.loading')}</p>
          </div>
        </div>
      )}
      {contextMenu && (
        <div 
          className="fixed bg-white border border-gray-200 shadow-xl rounded-lg py-1 z-50 min-w-[200px]"
          style={{ top: contextMenu.y, left: contextMenu.x }}
        >
          {!isFolderSelected && (
            <button onClick={handleRightClickSelect} className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100 flex items-center gap-2 border-b border-gray-50">
              <MousePointer2 size={14} /> {t('explorer.selectFile')}
            </button>
          )}
          <button onClick={handleRevealInExplorer} className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-100 flex items-center gap-2">
            <FolderSearch size={14} /> {isFolderSelected ? t('explorer.revealFolder') : t('explorer.revealFile')}
          </button>
        </div>
      )}

      <div className="flex justify-between items-center mb-6">
        <div className="flex items-center gap-6">
          <h1 className="text-3xl font-bold text-text">{t('explorer.title')}</h1>
        </div>
        
        <div className="flex items-center gap-2">
          <button 
            onClick={handleRefresh}
            disabled={isRefreshing}
            className="flex items-center gap-2 text-sm font-bold text-gray-500 hover:text-gray-800 bg-white px-4 py-2 rounded-xl border border-border shadow-sm transition-all active:scale-95 disabled:opacity-60"
          >
            <RefreshCw size={16} className={isRefreshing ? 'animate-spin' : ''} /> {t('explorer.refresh')}
          </button>
        </div>
      </div>

      <div className="flex flex-1 gap-6 overflow-hidden">
        {!isLoading && !loadError && captures.length === 0 ? (
          <div className="w-full h-full flex items-center justify-center">
            <div className="w-full max-w-xl rounded-2xl border border-gray-200 bg-white shadow-sm p-6 text-center">
              <h2 className="text-2xl font-bold text-gray-800 mb-2">
                {t('explorer.noCaptures')}
              </h2>
              <p className="text-sm text-gray-600 mb-4">
                {t('explorer.noCapturesHint')}
              </p>
              <button
                onClick={fetchData}
                className="px-4 py-2 rounded-lg bg-gray-800 text-white text-sm font-semibold hover:bg-gray-900 transition-colors"
              >
                {t('common.retry')}
              </button>
            </div>
          </div>
        ) : (
          <>
        <div className="w-1/3 bg-white rounded-2xl border border-border flex flex-col overflow-hidden shadow-sm">
          <div className="p-4 bg-gray-50/50 border-b border-border flex justify-between items-center">
            <span className="text-xs font-semibold text-gray-400 uppercase tracking-widest">{t('explorer.navigation')}</span>
            {selectedIds.length > 0 && (
              <button 
                onClick={() => { setSelectedIds([]); setSelectionMode(false); }}
                className="text-xs font-semibold text-danger uppercase hover:underline"
              >
                {t('explorer.clear', { count: selectedIds.length })}
              </button>
            )}
          </div>
          <div className="flex-1 overflow-y-auto p-4 custom-scrollbar">
            <FileTree 
              node={treeData} 
              onSelect={handleSelect} 
              selectedItems={selectedItems} 
              onContextMenu={handleContextMenu}
              selectionMode={selectionMode}
            />
          </div>
        </div>

        <div className="flex-1 bg-white rounded-2xl border border-border flex flex-col items-center justify-center relative overflow-hidden shadow-sm">
          <PreviewPanel 
            selectedItems={selectedItems} 
            onUpdateMetadata={handleUpdateMetadata}
            onOpenAnnotator={handleOpenInAnnotator}
          />
        </div>
          </>
        )}
      </div>
      </div>
    </ExplorerBoundary>
  );
}

export function Explorer() {
  return <ExplorerInner />;
}
