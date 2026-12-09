import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { useAppStore, type AppTab } from './stores/useAppStore';
import { Sidebar } from './components/Sidebar';
import { LivePredict } from './pages/LivePredict';
import { Explorer } from './pages/Explorer';
import { Settings } from './pages/Settings';
import { Loader2, CheckCircle2, DownloadCloud } from 'lucide-react';
import ChangelogPage from './pages/Changelog';
import { PICLoginModal } from './components/PICLoginModal';
import { OperatorAuthModal } from './pages/LivePredict/components/OperatorAuthModal';
import { buildApiUrl } from './lib/api';
import { useT } from './i18n/useT';

const Annotator = lazy(() => import('./pages/Annotator'));

function App() {
  const t = useT();
  const {
    activeTab,
    setActiveTab,
    isBackendConnected,
    setBackendConnected,
    updateInfo,
    dismissStartupPrompt,
    picName,
    setPicName,
    clearPicName,
    setIsEditingPic,
    setAuthMode,
    authMode,
    authVerifiedForPic,
  } = useAppStore();
  const [toast, setToast] = useState<{message: string, visible: boolean}>({ message: '', visible: false });
  const hasConnectedOnceRef = useRef(false);
  const [mountedTabs, setMountedTabs] = useState<ReadonlySet<AppTab>>(
    () => new Set<AppTab>(['predict']),
  );
  useEffect(() => {
    setMountedTabs((prev) => (prev.has(activeTab) ? prev : new Set(prev).add(activeTab)));
  }, [activeTab]);
  const picNameRef = useRef(picName);
  useEffect(() => {
    picNameRef.current = picName;
  }, [picName]);

  const authLocked =
    authMode !== 'disabled' && Boolean(picName?.trim()) && authVerifiedForPic !== picName;

  useEffect(() => {
    if (authLocked && activeTab !== 'predict') {
      setActiveTab('predict');
    }
  }, [authLocked, activeTab, setActiveTab]);
  const showStartupUpdatePrompt =
    isBackendConnected && updateInfo.available && updateInfo.startupPromptVisible;

  useEffect(() => {
    // Toast Listener
    const handleToast = (e: Event) => {
       const customEvent = e as CustomEvent<{message: string}>;
       setToast({ message: customEvent.detail.message, visible: true });
       setTimeout(() => setToast(prev => ({ ...prev, visible: false })), 3000);
    };
    window.addEventListener('show-toast', handleToast);
    return () => {
      window.removeEventListener('show-toast', handleToast);
    };
  }, []);

  useEffect(() => {
    if (!isBackendConnected) return;
    if (picName && picName.trim()) return;
    setIsEditingPic(true);
  }, [isBackendConnected, picName, setIsEditingPic]);

  useEffect(() => {
    const checkConnection = async () => {
      const ping = async (url: string) => {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 1200);
        try {
          const res = await fetch(url, { signal: controller.signal, cache: 'no-cache' });
          return res.ok;
        } catch {
          return false;
        } finally {
          clearTimeout(timeoutId);
        }
      };

      if (await ping('http://127.0.0.1:18000/api/health')) {
        try {
          const configRes = await fetch(buildApiUrl('/api/config'), { cache: 'no-cache' });
          if (configRes.ok) {
            const configData = await configRes.json();
            setAuthMode(configData?.auth?.mode === 'disabled' ? 'disabled' : 'online');
            const picNameFromConfig = configData?.device_info?.pic_name ?? null;
            if (picNameFromConfig) {
              if (picNameRef.current !== picNameFromConfig) {
                setPicName(picNameFromConfig);
              }
            } else if (picNameRef.current !== null) {
              clearPicName();
            }
          }
        } catch (err) {
          console.error('Gagal sinkronisasi PIC dari backend:', err);
        }

        hasConnectedOnceRef.current = true;
        setBackendConnected(true);
      } else if (!hasConnectedOnceRef.current) {
        setBackendConnected(false);
      }
    };

    // Check immediately
    checkConnection();

    // Poll quickly while waiting for backend startup.
    const interval = setInterval(checkConnection, isBackendConnected ? 2000 : 500);
    return () => {
      clearInterval(interval);
    }
  }, [isBackendConnected, setBackendConnected, setPicName, clearPicName, setAuthMode]);

  if (!isBackendConnected) {
    return (
      <div className="flex h-screen bg-background text-text items-center justify-center flex-col gap-4">
        <Loader2 size={48} className="animate-spin text-accent" />
        <h1 className="text-xl font-light">{t('app.initializing')}</h1>
        <p className="text-sm text-gray-500">{t('app.initializingHint')}</p>
      </div>
    );
  }

  return (
    <div className="flex h-screen bg-background text-text overflow-hidden relative">
      <PICLoginModal />
      <OperatorAuthModal />

      {/* Toast Notification */}
      <div className={`absolute top-6 right-6 z-50 transition-all duration-300 transform ${toast.visible ? 'translate-y-0 opacity-100 pointer-events-auto' : '-translate-y-4 opacity-0 pointer-events-none'}`}>
          <div className="bg-white border border-green-200 text-green-800 px-4 py-3 rounded-lg shadow-lg flex items-center gap-3">
              <CheckCircle2 size={20} className="text-green-500" />
              <span className="font-medium text-sm">{toast.message}</span>
          </div>
      </div>

      {/* Global Sidebar */}
      <Sidebar />

      {/* Main Content Area */}
      <main className="flex-1 relative min-w-0">
        <div className={activeTab === 'predict' ? 'block h-full' : 'hidden h-full'}>
          <LivePredict />
        </div>
        <div className={activeTab === 'explorer' ? 'block h-full' : 'hidden h-full'}>
          <Explorer />
        </div>
        {mountedTabs.has('annotator') && (
          <div className={activeTab === 'annotator' ? 'block h-full' : 'hidden h-full'}>
            <Suspense fallback={<div className="h-full bg-[#f8fafc]" />}>
              <Annotator />
            </Suspense>
          </div>
        )}
        <div className={activeTab === 'changelog' ? 'block h-full' : 'hidden h-full'}>
          <ChangelogPage />
        </div>
        <div className={activeTab === 'settings' ? 'block h-full' : 'hidden h-full'}>
          <Settings />
        </div>
      </main>

      {showStartupUpdatePrompt && (
        <div className="absolute inset-0 z-[60] bg-black/45 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl bg-white border border-gray-200 shadow-2xl p-6">
            <div className="flex items-start gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
                <DownloadCloud size={18} />
              </div>
              <div>
                <h2 className="text-lg font-bold text-gray-900">{t('app.updateAvailable')}</h2>
                <p className="text-sm text-gray-600 mt-1">
                  {t('app.versionAvailable', {
                    version: updateInfo.version || t('app.latest'),
                  })}
                </p>
              </div>
            </div>

            {!updateInfo.ready && (
              <div className="mb-4 rounded-xl bg-gray-50 border border-gray-100 p-3">
                <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-gray-500 mb-2">
                  <span>{t('app.downloadingUpdate')}</span>
                  <span>{updateInfo.progress}%</span>
                </div>
                <div className="w-full h-1.5 bg-gray-200 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-blue-500 transition-all duration-300"
                    style={{ width: `${updateInfo.progress}%` }}
                  />
                </div>
              </div>
            )}

            <p className="text-xs text-gray-500 mb-5">
              {t('app.updateDescription')}
            </p>

            <div className="flex items-center justify-end gap-2">
              <button
                onClick={dismissStartupPrompt}
                className="px-4 py-2 rounded-lg border border-gray-200 text-gray-700 text-sm font-semibold hover:bg-gray-50 transition-colors"
              >
                {t('app.continueWithoutUpdating')}
              </button>
              <button
                onClick={() => window.ipcRenderer.send('install-update')}
                disabled={!updateInfo.ready}
                className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {updateInfo.ready ? t('app.updateNow') : t('app.preparingUpdate')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
