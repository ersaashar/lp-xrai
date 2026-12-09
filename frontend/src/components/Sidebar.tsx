import {
  Video,
  FileSearch,
  Settings,
  PenTool,
  LucideIcon,
  FileText,
  Menu,
  PanelLeftClose,
} from 'lucide-react';
import { useAppStore, AppTab } from '../stores/useAppStore';
import { useT } from '../i18n/useT';
import { LanguageSwitcher } from './LanguageSwitcher';
import { clsx } from 'clsx';

interface NavItemProps {
  id: AppTab;
  icon: LucideIcon;
  label: string;
  isActive: boolean;
  sidebarExpanded: boolean;
  onSelect: (id: AppTab) => void;
}

function NavItem({
  id,
  icon: Icon,
  label,
  isActive,
  sidebarExpanded,
  onSelect,
}: NavItemProps) {
  return (
    <div className="relative group mb-1 px-2 w-full">
      <button
        type="button"
        onClick={() => onSelect(id)}
        className={clsx(
          "w-full py-2.5 rounded-lg transition-colors duration-150 flex items-center gap-3",
          sidebarExpanded ? "px-3 justify-start" : "px-0 justify-center",
          isActive
            ? "text-accent bg-red-50 font-medium shadow-sm"
            : "text-gray-500 hover:text-accent hover:bg-gray-100"
        )}
        aria-label={label}
      >
        <Icon size={22} strokeWidth={2} className="shrink-0" />
        {sidebarExpanded && (
          <span className="text-sm truncate select-none">{label}</span>
        )}
      </button>
      {/* Tooltip when collapsed */}
      {!sidebarExpanded && (
        <span className="absolute left-full ml-2 top-1/2 -translate-y-1/2 bg-gray-800 text-white text-xs font-medium px-2 py-1 rounded shadow-lg opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity duration-150 whitespace-nowrap pointer-events-none select-none z-50">
          {label}
        </span>
      )}
    </div>
  );
}

export function Sidebar() {
  const {
    activeTab,
    setActiveTab,
    sidebarExpanded,
    setSidebarExpanded,
    picName,
    authVerifiedForPic,
    authMode,
  } = useAppStore();
  const t = useT();

  const authLocked =
    authMode !== 'disabled' &&
    Boolean(picName && picName.trim()) &&
    authVerifiedForPic !== picName;

  return (
    <aside
      className={clsx(
        "bg-sidebar flex flex-col py-4 border-r border-border h-full shadow-sm z-40 shrink-0 transition-[width] duration-200 select-none",
        sidebarExpanded ? "w-56" : "w-16",
        authLocked && "pointer-events-none opacity-40 grayscale blur-[2px]"
      )}
    >
      {/* Top Header: Logo + Brand + Toggle */}
      <div className={clsx("mb-4 flex flex-col items-center gap-2 px-2", sidebarExpanded && "items-stretch")}>
        <div className="flex items-center justify-between gap-2 px-1">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="w-10 h-10 rounded-xl overflow-hidden border border-red-100 shadow-sm shrink-0">
              <img src="liolio-512x512.png" alt="xrai" className="w-full h-full object-cover" />
            </div>
            {sidebarExpanded && (
              <span className="font-bold text-base tracking-tight text-gray-800 truncate">
                xrai
              </span>
            )}
          </div>
          {sidebarExpanded && (
            <button
              type="button"
              onClick={() => setSidebarExpanded(false)}
              className="p-1.5 rounded-lg text-gray-400 hover:text-accent hover:bg-gray-100 transition-colors"
              title={t('sidebar.collapse')}
              aria-label={t('sidebar.collapse')}
            >
              <PanelLeftClose size={18} />
            </button>
          )}
        </div>
        {!sidebarExpanded && (
          <button
            type="button"
            onClick={() => setSidebarExpanded(true)}
            className="p-1.5 rounded-lg text-gray-400 hover:text-accent hover:bg-gray-100 transition-colors"
            title={t('sidebar.expand')}
            aria-label={t('sidebar.expand')}
          >
            <Menu size={18} />
          </button>
        )}
      </div>

      {/* Nav Items */}
      <nav className="flex flex-col w-full">
        <NavItem
          id="predict"
          icon={Video}
          label={t('sidebar.predict')}
          isActive={activeTab === 'predict'}
          sidebarExpanded={sidebarExpanded}
          onSelect={setActiveTab}
        />
        <NavItem
          id="explorer"
          icon={FileSearch}
          label={t('sidebar.explorer')}
          isActive={activeTab === 'explorer'}
          sidebarExpanded={sidebarExpanded}
          onSelect={setActiveTab}
        />
        <NavItem
          id="annotator"
          icon={PenTool}
          label={t('sidebar.annotator')}
          isActive={activeTab === 'annotator'}
          sidebarExpanded={sidebarExpanded}
          onSelect={setActiveTab}
        />
        <NavItem
          id="changelog"
          icon={FileText}
          label={t('sidebar.changelog')}
          isActive={activeTab === 'changelog'}
          sidebarExpanded={sidebarExpanded}
          onSelect={setActiveTab}
        />
      </nav>

      {/* Bottom Section */}
      <div className="mt-auto flex flex-col w-full pt-2 border-t border-gray-100">
        <LanguageSwitcher />
        <NavItem
          id="settings"
          icon={Settings}
          label={t('sidebar.settings')}
          isActive={activeTab === 'settings'}
          sidebarExpanded={sidebarExpanded}
          onSelect={setActiveTab}
        />
      </div>
    </aside>
  );
}
