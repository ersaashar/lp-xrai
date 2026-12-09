import { useEffect, useRef, useState } from 'react';
import { Check, Languages } from 'lucide-react';
import { clsx } from 'clsx';
import { LOCALE_OPTIONS } from '../i18n';
import { useT } from '../i18n/useT';
import { useAppStore } from '../stores/useAppStore';

export function LanguageSwitcher() {
  const { locale, setLocale, sidebarExpanded } = useAppStore();
  const t = useT();
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (!wrapperRef.current) return;
      if (!wrapperRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    };
    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);


  return (
    <div ref={wrapperRef} className="relative group mb-1 px-2 w-full">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={clsx(
          'w-full py-2.5 rounded-lg transition-colors duration-150 flex items-center gap-3',
          sidebarExpanded ? 'px-3 justify-start' : 'px-0 justify-center',
          open
            ? 'text-accent bg-red-50 font-medium shadow-sm'
            : 'text-gray-500 hover:text-accent hover:bg-gray-100',
        )}
        aria-label={t('sidebar.language')}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <Languages size={22} strokeWidth={2} className="shrink-0" />
        {sidebarExpanded && (
          <span className="text-sm truncate select-none">{t('sidebar.language')}</span>
        )}
      </button>

      {/* Tooltip when collapsed */}
      {!sidebarExpanded && (
        <span className="absolute left-full ml-2 top-1/2 -translate-y-1/2 bg-gray-800 text-white text-xs font-medium px-2 py-1 rounded shadow-lg opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity duration-150 whitespace-nowrap pointer-events-none select-none z-50">
          {t('sidebar.language')}
        </span>
      )}

      {open && (
        <div
          role="menu"
          aria-label={t('sidebar.language')}
          className="absolute bottom-full left-2 mb-1 w-48 rounded-xl border border-gray-200 bg-white shadow-xl py-1 z-50"
        >
          {LOCALE_OPTIONS.map((option) => {
            const isSelected = option.value === locale;
            return (
              <button
                key={option.value}
                type="button"
                role="menuitemradio"
                aria-checked={isSelected}
                onClick={() => {
                  setLocale(option.value);
                  setOpen(false);
                }}
                className={clsx(
                  'w-full flex items-center justify-between gap-2 px-3 py-2 text-left text-sm transition-colors',
                  isSelected
                    ? 'text-accent bg-red-50 font-semibold'
                    : 'text-gray-600 hover:bg-gray-50',
                )}
              >
                <span className="truncate">{option.label}</span>
                {isSelected && <Check size={14} className="shrink-0" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
