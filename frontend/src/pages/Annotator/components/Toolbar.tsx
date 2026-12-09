import React from 'react';
import { MousePointer2, Square, PenTool as PenIcon, Hand, ZoomIn, ZoomOut, Save, Undo2, Redo2, LucideIcon } from 'lucide-react';
import { clsx } from 'clsx';
import { Tool } from '../types';
import { useT } from '../../../i18n/useT';

interface ToolbarProps {
  tool: Tool;
  setTool: (tool: Tool) => void;
  scale: number;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onSave: () => void;
}

export const Toolbar: React.FC<ToolbarProps> = ({ 
  tool, setTool, scale, onZoomIn, onZoomOut, onSave 
}) => {
  const t = useT();
  const ToolButton = ({ toolId, icon: Icon, label }: { toolId: Tool, icon: LucideIcon, label: string }) => (
    <button
      onClick={() => setTool(toolId)}
      className={clsx(
        "p-2.5 rounded-xl transition-all relative group",
        tool === toolId ? "bg-accent text-white shadow-lg shadow-accent/20 scale-105" : "text-gray-400 hover:text-gray-600 hover:bg-gray-100"
      )}
    >
      <Icon size={20} strokeWidth={2.5} />
      <span className="absolute -bottom-10 left-1/2 -translate-x-1/2 bg-gray-800 text-white text-xs px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity whitespace-nowrap pointer-events-none z-[100]">
        {label}
      </span>
    </button>
  );

  return (
    <div className="h-16 bg-white border-b border-border flex items-center px-6 justify-between shrink-0 shadow-sm z-20">
      
      {/* Tools Section */}
      <div className="flex items-center gap-1.5 bg-gray-50/50 p-1.5 rounded-2xl border border-gray-100">
        <ToolButton toolId="select" icon={MousePointer2} label={t('annotator.toolSelect')} />
        <div className="w-px h-6 bg-gray-200 mx-1" />
        <ToolButton toolId="rectangle" icon={Square} label={t('annotator.toolRectangle')} />
        <ToolButton toolId="pen" icon={PenIcon} label={t('annotator.toolPen')} />
        <div className="w-px h-6 bg-gray-200 mx-1" />
        <ToolButton toolId="pan" icon={Hand} label={t('annotator.toolPan')} />
      </div>

      {/* Center - History (Placeholder) */}
      <div className="hidden md:flex items-center gap-2">
         <button className="p-2 text-gray-300 hover:text-gray-500 transition-colors"><Undo2 size={18}/></button>
         <button className="p-2 text-gray-300 hover:text-gray-500 transition-colors"><Redo2 size={18}/></button>
      </div>

      {/* Right - Zoom & Actions */}
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-3 bg-gray-50/50 px-3 py-1.5 rounded-xl border border-gray-100">
          <button onClick={onZoomOut} className="p-1 text-gray-400 hover:text-gray-600 transition-colors"><ZoomOut size={18}/></button>
          <span className="text-xs font-semibold text-gray-500 w-12 text-center tabular-nums">{Math.round(scale * 100)}%</span>
          <button onClick={onZoomIn} className="p-1 text-gray-400 hover:text-gray-600 transition-colors"><ZoomIn size={18}/></button>
        </div>

        <button 
          onClick={onSave}
          className="flex items-center gap-2 bg-blue-600 text-white px-5 py-2 rounded-xl font-bold text-sm hover:bg-blue-700 shadow-md shadow-blue-200 active:scale-95 transition-all"
        >
          <Save size={18} /> {t('annotator.saveWork')}
        </button>
      </div>
    </div>
  );
};
