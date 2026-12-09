import React, { useState, useEffect, useRef } from 'react';
import { DEFAULT_CLASSES } from '../constants';
import { Search, X, Plus } from 'lucide-react';
import { useT } from '../../../i18n/useT';

interface LabelPopupProps {
  position: { x: number, y: number };
  onSelect: (label: string, color: string) => void;
  onCancel: () => void;
}

export const LabelPopup: React.FC<LabelPopupProps> = ({ position, onSelect, onCancel }) => {
  const t = useT();
  const [search, setSearch] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const filtered = DEFAULT_CLASSES.filter(c => 
    c.name.toLowerCase().includes(search.toLowerCase())
  );

  const exactMatch = DEFAULT_CLASSES.find(c => c.name.toLowerCase() === search.toLowerCase().trim());

  const handleCreateNew = () => {
    if (!search.trim()) return;
    // Generate a random color or a specific color for custom classes
    const randomColor = '#' + Math.floor(Math.random()*16777215).toString(16).padStart(6, '0');
    onSelect(search.trim().toLowerCase().replace(/\s+/g, '_'), randomColor);
  };

  return (
    <div 
      className="fixed z-[100] bg-white rounded-xl shadow-2xl border border-border w-64 overflow-hidden flex flex-col"
      style={{ top: position.y, left: position.x }}
      onClick={(e) => e.stopPropagation()}
    >
      <div className="p-3 border-b border-border bg-gray-50 flex items-center justify-between">
        <span className="text-xs font-black text-gray-400 uppercase tracking-widest">{t('annotator.selectClass')}</span>
        <button onClick={onCancel} className="text-gray-400 hover:text-gray-600">
          <X size={14} />
        </button>
      </div>

      <div className="p-2 border-b border-border relative">
        <Search size={14} className="absolute left-4 top-1/2 -translate-y-1/2 text-gray-400" />
        <input 
          ref={inputRef}
          type="text" 
          placeholder={t('annotator.searchClass')}
          className="w-full pl-8 pr-3 py-1.5 bg-gray-100 rounded-lg text-sm outline-none focus:ring-2 focus:ring-accent/20"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              if (exactMatch) {
                onSelect(exactMatch.name, exactMatch.color);
              } else if (filtered.length > 0 && search.trim() === '') {
                onSelect(filtered[0].name, filtered[0].color);
              } else if (search.trim()) {
                handleCreateNew();
              }
            }
            if (e.key === 'Escape') onCancel();
          }}
        />
      </div>

      <div className="max-h-60 overflow-y-auto p-1 custom-scrollbar">
        {search.trim() && !exactMatch && (
          <button
            onClick={handleCreateNew}
            className="w-full flex items-center gap-3 px-3 py-2 rounded-lg bg-accent/5 text-accent hover:bg-accent/10 transition-colors text-left mb-1"
          >
            <Plus size={14} />
            <span className="text-sm font-bold truncate">{t('annotator.createClass', { name: search })}</span>
          </button>
        )}

        {filtered.map((c) => (
          <button
            key={c.name}
            onClick={() => onSelect(c.name, c.color)}
            className="w-full flex items-center gap-3 px-3 py-2 rounded-lg hover:bg-accent/5 group transition-colors text-left"
          >
            <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: c.color }} />
            <span className="text-sm font-bold text-gray-700 group-hover:text-accent capitalize">
              {c.name.replace(/_/g, ' ')}
            </span>
          </button>
        ))}
        {filtered.length === 0 && !search.trim() && (
          <div className="p-4 text-center text-xs text-gray-400 italic">{t('annotator.noClasses')}</div>
        )}
      </div>
    </div>
  );
};
