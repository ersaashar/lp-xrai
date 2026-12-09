import React, { useState, useEffect, useMemo, useRef } from 'react';
import { useAppStore } from '../stores/useAppStore';
import { buildApiUrl } from '../lib/api';
import { Check, ChevronDown, UserCircle } from 'lucide-react';
import { useT } from '../i18n/useT';

export const PICLoginModal = () => {
  const { picName, setPicName, isEditingPic, setIsEditingPic } = useAppStore();
  const t = useT();
  const isRequiredPicSelection = !picName || !picName.trim();
  
  // Local state for dropdown
  const [selectedPic, setSelectedPic] = useState(picName || '');
  const [isLoading, setIsLoading] = useState(false);
  const isCancelDisabled = isLoading || isRequiredPicSelection;
  const isLogoutDisabled = isLoading || isRequiredPicSelection;
  const [error, setError] = useState('');
  
  // State for PIC list from middleware
  const [allowedPics, setAllowedPics] = useState<string[]>([]);
  const [isFetchingPics, setIsFetchingPics] = useState(true);
  const [query, setQuery] = useState(picName || '');
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const comboboxRef = useRef<HTMLDivElement | null>(null);

  const filteredPics = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return allowedPics;
    return allowedPics.filter((name) => name.toLowerCase().includes(q));
  }, [allowedPics, query]);

  // Fetch PIC list from server when edit modal opens
  useEffect(() => {
    const fetchPics = async () => {
      try {
        const response = await fetch(buildApiUrl('/api/config/pics'));
        if (!response.ok) throw new Error('Failed to fetch PIC list');
        
        const data = await response.json();
        setAllowedPics(data.pics || []);
      } catch (err) {
        console.error(err);
      } finally {
        setIsFetchingPics(false);
      }
    };

    if (isEditingPic) {
      fetchPics();
    }
  }, [isEditingPic]);

  // Sync selection with current PIC when modal opens
  useEffect(() => {
    if (isEditingPic) {
      setSelectedPic(picName || '');
      setQuery(picName || '');
      setIsOpen(false);
      setActiveIndex(0);
      setError('');
    }
  }, [isEditingPic, picName]);

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (!comboboxRef.current) return;
      if (!comboboxRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    setActiveIndex(0);
  }, [query, isOpen]);

  // Show modal only while editing PIC
  if (!isEditingPic) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPic.trim()) {
      setError(t('picLogin.selectRequired'));
      return;
    }
    
    setIsLoading(true);
    setError('');

    try {
      const response = await fetch(buildApiUrl('/api/config'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_info: { pic_name: selectedPic } }),
      });

      if (!response.ok) {
        setError(t('picLogin.serverError', { status: response.status }));
        return;
      }

      setPicName(selectedPic);
      setIsEditingPic(false);
    } catch {
      setError(t('picLogin.networkError'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleLogout = async () => {
    setIsLoading(true);
    setError('');

    try {
      const response = await fetch(buildApiUrl('/api/config'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_info: { pic_name: null } }),
      });

      if (!response.ok) {
        setError(t('picLogin.logoutFailed'));
        return;
      }

      setPicName(null);
      setIsEditingPic(false);
    } catch {
      setError(t('picLogin.logoutFailed'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectPic = (value: string) => {
    setSelectedPic(value);
    setQuery(value);
    setIsOpen(false);
    setActiveIndex(0);
  };

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!isOpen && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      if (filteredPics.length > 0) {
        setIsOpen(true);
      }
      e.preventDefault();
      return;
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (filteredPics.length === 0) return;
      setActiveIndex((prev) => Math.min(prev + 1, filteredPics.length - 1));
      return;
    }

    if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (filteredPics.length === 0) return;
      setActiveIndex((prev) => Math.max(prev - 1, 0));
      return;
    }

    if (e.key === 'Enter') {
      if (isOpen && filteredPics.length > 0) {
        e.preventDefault();
        handleSelectPic(filteredPics[activeIndex] || filteredPics[0]);
      }
      return;
    }

    if (e.key === 'Escape') {
      if (isOpen) {
        e.preventDefault();
        setIsOpen(false);
      }
      return;
    }
  };

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="bg-white rounded-[24px] shadow-2xl p-8 w-full max-w-md mx-4 transform transition-all text-slate-900 border border-slate-100">
        
        {/* Header */}
        <div className="text-center mb-8">
          <div className="w-16 h-16 bg-red-50 text-red-600 rounded-full flex items-center justify-center mx-auto mb-5 shadow-sm border border-red-100">
            <UserCircle size={32} strokeWidth={2} />
          </div>
          <h2 className="text-[22px] font-extrabold text-slate-800">
            {t('picLogin.title')}
          </h2>
        </div>

        <form onSubmit={handleSave}>
          {/* Form content */}
          <div className="space-y-2 text-left">
            <label htmlFor="picName" className="block text-[13px] font-bold text-slate-700">
              {t('picLogin.selectFromList')}
            </label>
            <div ref={comboboxRef} className="relative">
              <input
                id="picName"
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setIsOpen(true);
                }}
                onFocus={() => {
                  if (!isLoading && !isFetchingPics) setIsOpen(true);
                }}
                onKeyDown={handleSearchKeyDown}
                disabled={isLoading || isFetchingPics}
                placeholder={isFetchingPics ? t('picLogin.loadingData') : t('picLogin.searchPlaceholder')}
                autoComplete="off"
                className="w-full px-4 py-3.5 pr-10 rounded-xl border border-slate-200 focus:ring-[3px] focus:ring-red-500/20 focus:border-red-500 outline-none transition-all bg-white disabled:bg-slate-50 font-medium text-slate-700 text-[15px]"
              />
              <ChevronDown
                size={18}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none"
              />

              {isOpen && !isLoading && !isFetchingPics && (
                <div className="absolute z-20 mt-2 w-full rounded-xl border border-slate-200 bg-white shadow-xl max-h-64 overflow-auto">
                  {filteredPics.length > 0 ? (
                    filteredPics.map((name, index) => {
                      const isActive = index === activeIndex;
                      const isSelected = name === selectedPic;
                      return (
                        <button
                          key={name}
                          type="button"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => handleSelectPic(name)}
                          className={`w-full text-left px-4 py-2.5 text-sm flex items-center justify-between gap-2 ${
                            isActive ? 'bg-red-50 text-red-700' : 'text-slate-700 hover:bg-slate-50'
                          }`}
                        >
                          <span className="truncate">{name}</span>
                          {isSelected && <Check size={14} className="shrink-0" />}
                        </button>
                      );
                    })
                  ) : (
                    <div className="px-4 py-3 text-sm text-slate-500">{t('picLogin.notFound')}</div>
                  )}
                </div>
              )}
            </div>
          </div>

          {error && (
            <p className="text-red-500 text-sm font-semibold flex items-center gap-1.5 bg-red-50 p-3 rounded-lg border border-red-100 mt-4">
              {error}
            </p>
          )}

          {/* Divider */}
          <hr className="my-6 border-slate-100" />

          {/* Actions */}
          <div className="flex justify-between items-center">
            {/* Left button */}
            <button
              type="button"
              onClick={handleLogout}
              disabled={isLogoutDisabled}
              className={`font-bold py-3 px-6 rounded-xl transition-colors text-[14px] ${
                isLogoutDisabled
                  ? 'bg-red-100 text-red-300 cursor-not-allowed opacity-80'
                  : 'text-red-600 bg-red-50 hover:bg-red-100'
              }`}
            >
              {t('picLogin.logout')}
            </button>
            
            {/* Right buttons */}
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setIsEditingPic(false)}
                disabled={isCancelDisabled}
                className={`font-bold py-3 px-6 rounded-xl transition-colors text-[14px] ${
                  isCancelDisabled
                    ? 'bg-slate-100 text-slate-400 cursor-not-allowed opacity-80'
                    : 'bg-slate-50 hover:bg-slate-100 text-slate-700'
                }`}
              >
                {t('common.cancel')}
              </button>
              <button
                type="submit"
                disabled={isLoading || isFetchingPics || !selectedPic}
                className="bg-[#dc2626] hover:bg-red-700 text-white font-bold py-3 px-6 rounded-xl transition-all disabled:opacity-50 shadow-sm text-[14px]"
              >
                {t('common.saveChanges')}
              </button>
            </div>
          </div>
        </form>

      </div>
    </div>
  );
};
