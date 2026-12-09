import { create } from 'zustand';
import { ImageFile } from '../pages/Annotator/types';
import {
  applyDocumentLanguage,
  getStoredLocale,
  persistLocale,
  translate,
  type Locale,
} from '../i18n';

export type AppTab =
  | 'predict'
  | 'explorer'
  | 'settings'
  | 'annotator'
  | 'guidebook'
  | 'changelog';

export type AuthMode = 'online' | 'disabled';

export interface UpdateInfo {
  available: boolean;
  checking: boolean;
  ready: boolean;
  version: string | null;
  progress: number;
  startupPromptVisible: boolean;
  startupPromptDismissed: boolean;
  startupPromptShownThisSession: boolean;
}

interface AppState {
  activeTab: AppTab;
  isBackendConnected: boolean;
  annotatorImages: ImageFile[];
  sidebarExpanded: boolean;
  updateInfo: UpdateInfo;
  picName: string | null;
  isEditingPic: boolean; 
  authVerifiedForPic: string | null;
  authMode: AuthMode;
  locale: Locale;

  setActiveTab: (tab: AppTab) => void;
  setBackendConnected: (connected: boolean) => void;
  setSidebarExpanded: (expanded: boolean) => void;
  setAnnotatorImages: (images: ImageFile[]) => void;
  setUpdateInfo: (info: Partial<UpdateInfo>) => void;
  dismissStartupPrompt: () => void;
  setPicName: (name: string | null) => void;
  clearPicName: () => void; 
  setIsEditingPic: (isEditing: boolean) => void; 
  markAuthVerified: (name: string) => void;
  clearAuthVerified: () => void;
  setAuthMode: (mode: AuthMode) => void;
  setLocale: (locale: Locale) => void;
}

type UpdaterWindow = Window & { __xraiUpdaterListenersBound?: boolean };

export const useAppStore = create<AppState>((set, get) => {
  const appWindow = window as UpdaterWindow;
  const initialLocale = getStoredLocale();
  applyDocumentLanguage(initialLocale);

  // --- Auto-Updater Listeners (Global) ---
  if (window.ipcRenderer && !appWindow.__xraiUpdaterListenersBound) {
    appWindow.__xraiUpdaterListenersBound = true;

    window.ipcRenderer.on('update-checking', () => {
        set((state) => ({
          updateInfo: {
            ...state.updateInfo,
            checking: true,
            progress: state.updateInfo.ready ? 100 : state.updateInfo.progress,
          },
        }));
    });

    window.ipcRenderer.on('update-available', (_event, version) => {
        set((state) => ({
          // Show startup prompt only once per app session.
          // If user already dismissed it, do not re-open in this session.
          updateInfo: {
            ...state.updateInfo,
            available: true,
            checking: false,
            version: version as string,
            startupPromptVisible:
              !state.updateInfo.startupPromptDismissed &&
              !state.updateInfo.startupPromptShownThisSession,
            startupPromptShownThisSession: true,
          },
        }));
    });

    window.ipcRenderer.on('download-progress', (_event, progress) => {
        set((state) => ({ updateInfo: { ...state.updateInfo, progress: Math.round(progress as number) } }));
    });

    window.ipcRenderer.on('update-not-available', () => {
        set((state) => ({
          updateInfo: {
            ...state.updateInfo,
            checking: false,
            // Do not downgrade state if we already have an available/ready update.
            available: state.updateInfo.available || state.updateInfo.ready,
            version:
              state.updateInfo.available || state.updateInfo.ready
                ? state.updateInfo.version
                : null,
            progress:
              state.updateInfo.available || state.updateInfo.ready
                ? state.updateInfo.progress
                : 0,
          },
        }));
        const updateInfo = useAppStore.getState().updateInfo;
        if (!updateInfo.available && !updateInfo.ready) {
          window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: translate(get().locale, 'app.toastUpdateUpToDate') } }));
        }
    });

    window.ipcRenderer.on('update-ready', () => {
        set((state) => ({
          updateInfo: {
            ...state.updateInfo,
            available: true,
            ready: true,
            checking: false,
            progress: 100,
          },
        }));
    });

    window.ipcRenderer.on('update-error', (_event, error) => {
        set((state) => ({
          updateInfo: state.updateInfo.ready
            ? { ...state.updateInfo, checking: false }
            : { ...state.updateInfo, checking: false, available: false, version: null, progress: 0, startupPromptVisible: false },
        }));
        const key = error === 'middleware_not_configured'
          ? 'settings.cloud.environmentMissing'
          : error === 'unsupported'
            ? 'settings.device.updatesDesktopOnly'
            : 'app.toastUpdateCheckFailed';
        window.dispatchEvent(new CustomEvent('show-toast', { detail: { message: translate(get().locale, key) } }));
    });
  }

  return {
    activeTab: 'predict' as AppTab,
    isBackendConnected: false,
    annotatorImages: [],
    sidebarExpanded: false,
    updateInfo: {
      available: false,
      checking: false,
      ready: false,
      version: null,
      progress: 0,
      startupPromptVisible: false,
      startupPromptDismissed: false,
      startupPromptShownThisSession: false,
    },
    picName: null, 
    isEditingPic: false,
    authVerifiedForPic: null,
    authMode: 'online',
    locale: initialLocale,

    setActiveTab: (tab) => set({ activeTab: tab }),
    setBackendConnected: (connected) =>
      set((state) =>
        state.isBackendConnected === connected
          ? state
          : { isBackendConnected: connected }
      ),
    setAnnotatorImages: (images) => set({ annotatorImages: images }),
    setSidebarExpanded: (expanded) => set({ sidebarExpanded: expanded }),
    setUpdateInfo: (info: Partial<UpdateInfo>) => set((state) => ({ updateInfo: { ...state.updateInfo, ...info } })),
    dismissStartupPrompt: () =>
      set((state) => ({
        updateInfo: {
          ...state.updateInfo,
          startupPromptVisible: false,
          startupPromptDismissed: true,
        },
      })),

    setPicName: (name: string | null) => {
      const nextPic = name && name.trim() ? name.trim() : null;
      set((state) => {
        if (state.picName === nextPic) return state;
        return { picName: nextPic, authVerifiedForPic: null };
      });
    },
    clearPicName: () => {
      set({ picName: null, authVerifiedForPic: null });
    },
    setIsEditingPic: (isEditing: boolean) => set({ isEditingPic: isEditing }),
    markAuthVerified: (name: string) =>
      set({ authVerifiedForPic: name.trim() || null }),
    clearAuthVerified: () => set({ authVerifiedForPic: null }),
    setAuthMode: (mode) => set({ authMode: mode }),
    setLocale: (locale) => {
      persistLocale(locale);
      applyDocumentLanguage(locale);
      set({ locale });
    },
  };
});
