import React from 'react';
import { clsx } from 'clsx';
import { Trash2, Tag, Box } from 'lucide-react';
import { Annotation } from '../types';
import { DEFAULT_CLASSES } from '../constants';
import { useT } from '../../../i18n/useT';

interface AnnotationListProps {
  annotations: Annotation[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onDelete: (id: string) => void;
  onUpdateLabel: (id: string, label: string) => void;
}

export const AnnotationList: React.FC<AnnotationListProps> = ({ 
  annotations, selectedId, onSelect, onDelete, onUpdateLabel 
}) => {
  const t = useT();
  return (
    <div className="w-72 bg-white border-l border-border flex flex-col shrink-0 shadow-sm z-10">
      <div className="p-4 border-b border-border bg-gray-50/50 flex justify-between items-center">
        <div className="flex items-center gap-2 text-gray-500">
          <Tag size={16} />
          <span className="text-xs font-semibold uppercase tracking-widest text-gray-400">{t('annotator.labelsCount', { count: annotations.length })}</span>
        </div>
      </div>
      
      <div className="flex-1 overflow-y-auto p-3 space-y-2 custom-scrollbar bg-gray-50/30">
        {annotations.map((ann) => (
          <div 
            key={ann.id}
            onClick={() => onSelect(ann.id)}
            onMouseEnter={() => onSelect(ann.id)}
            className={clsx(
              "p-3 rounded-xl border-2 transition-all group cursor-pointer",
              selectedId === ann.id 
                ? "bg-white border-accent shadow-md scale-[1.02]" 
                : "bg-white border-transparent hover:border-gray-200"
            )}
          >
            <div className="flex justify-between items-center gap-3">
              <div className="flex items-center gap-3 flex-1 min-w-0">
                <div className="w-2 h-8 rounded-full shrink-0" style={{ backgroundColor: ann.fill }} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Box size={12} className="text-gray-400" />
                    <select 
                      value={ann.label || ''}
                      onChange={(e) => onUpdateLabel(ann.id, e.target.value)}
                      className="text-xs font-semibold uppercase bg-transparent outline-none focus:text-accent truncate w-full"
                      style={{ color: selectedId === ann.id ? undefined : ann.fill }}
                    >
                      <option value="" disabled>{t('annotator.selectClass')}</option>
                      {DEFAULT_CLASSES.map(c => (
                        <option key={c.name} value={c.name} className="text-gray-700">{c.name.replace(/_/g, ' ')}</option>
                      ))}
                    </select>
                  </div>
                  <div className="text-xs font-bold text-gray-300 mt-0.5">
                    #{ann.id.split('-').pop()?.slice(-4)}
                  </div>
                </div>
              </div>
              
              <button 
                onClick={(e) => { e.stopPropagation(); onDelete(ann.id); }}
                className="p-2 text-gray-300 hover:text-danger hover:bg-red-50 rounded-lg transition-all opacity-0 group-hover:opacity-100"
              >
                <Trash2 size={14} />
              </button>
            </div>
          </div>
        ))}
        
        {annotations.length === 0 && (
          <div className="flex flex-col items-center justify-center py-20 text-center px-6">
            <div className="w-12 h-12 bg-gray-100 rounded-full flex items-center justify-center mb-4 text-gray-300">
               <Tag size={24} />
            </div>
            <p className="text-sm font-bold text-gray-400">{t('annotator.noLabels')}</p>
            <p className="text-xs text-gray-300 mt-1">{t('annotator.noLabelsHint')}</p>
          </div>
        )}
      </div>
    </div>
  );
};
