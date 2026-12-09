import React from 'react';
import { clsx } from 'clsx';
import { ImageIcon } from 'lucide-react';
import { ImageFile } from '../types';
import { useT } from '../../../i18n/useT';

interface ImageListProps {
  images: ImageFile[];
  currentImgIdx: number;
  onSelect: (idx: number) => void;
}

export const ImageList: React.FC<ImageListProps> = ({ images, currentImgIdx, onSelect }) => {
  const t = useT();
  return (
    <div className="w-56 bg-white border-r border-border flex flex-col shrink-0 shadow-sm z-10">
      <div className="p-4 border-b border-border bg-gray-50/50">
        <div className="flex items-center gap-2 text-gray-400">
          <ImageIcon size={16} />
          <span className="text-[10px] font-black uppercase tracking-widest">{t('annotator.bufferTitle')}</span>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-2 space-y-2 custom-scrollbar">
        {images.map((img, i) => (
          <div 
            key={img.id}
            onClick={() => onSelect(i)}
            className={clsx(
              "group p-2 rounded-xl cursor-pointer border-2 transition-all",
              i === currentImgIdx 
                ? "bg-blue-50 border-blue-200 text-blue-800 shadow-sm" 
                : "border-transparent hover:bg-gray-50 text-gray-500"
            )}
          >
            <div className="aspect-square bg-gray-100 rounded-lg overflow-hidden mb-2 border border-gray-200">
              <img src={img.url} className="w-full h-full object-cover" alt={t('annotator.thumbAlt')} />
            </div>
            <div className="text-[10px] font-bold truncate px-1">{img.name}</div>
          </div>
        ))}
      </div>
    </div>
  );
};
