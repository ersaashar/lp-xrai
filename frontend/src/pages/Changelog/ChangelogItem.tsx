import React, { useState } from 'react';
import { Calendar, CheckCircle, Image as ImageIcon, PlayCircle, ChevronDown, X } from 'lucide-react';
import { ChangelogEntry } from './types';
import { useT } from '../../i18n/useT';

// ==========================================
// HELPER FUNCTIONS
// ==========================================
function getDriveImageUrl(link: string): string {
  if (!link) return '';
  const idMatch = link.match(/[-\w]{25,}/);
  // [PERBAIKAN MUTLAK]: Menggunakan endpoint /preview resmi dari Google Drive.
  // Ini menghindari pemblokiran CORS/Hotlinking karena merender player resmi Google.
  return idMatch ? `https://drive.google.com/file/d/${idMatch[0]}/preview` : link;
}

function getEmbedVideoUrl(url: string): string {
  if (!url) return '';
  // Convert standard Youtube link to Embed link
  const ytMatch = url.match(/^.*(youtu.be\/|v\/|u\/\w\/|embed\/|watch\?v=|&v=)([^#&?]*).*/);
  if (ytMatch && ytMatch[2].length === 11) {
    return `https://www.youtube.com/embed/${ytMatch[2]}`;
  }
  // Convert Drive link to Preview link
  const driveMatch = url.match(/[-\w]{25,}/);
  if (url.includes('drive.google.com') && driveMatch) {
    return `https://drive.google.com/file/d/${driveMatch[0]}/preview`;
  }
  return url;
}

// ==========================================
// COMPONENT: MAIN CHANGELOG ITEM
// ==========================================
interface Props {
  item: ChangelogEntry;
}

export const ChangelogItem: React.FC<Props> = ({ item }) => {
  const t = useT();
  // Hanya buka otomatis jika versi ini adalah status "Latest"
  const [isExpanded, setIsExpanded] = useState(item.status === 'latest'); 
  
  // State untuk menyimpan link media yang sedang aktif untuk di-embed (Inline)
  const [activeImage, setActiveImage] = useState<string | null>(null);
  const [activeVideo, setActiveVideo] = useState<string | null>(null);

  return (
    <div className="relative w-full">
      {/* Timeline Dot */}
      <div className={`absolute -left-[41px] mt-1.5 h-[14px] w-[14px] rounded-full border-2 border-white shadow-sm transition-colors duration-300 ${isExpanded ? item.color : 'bg-gray-300'}`}></div>
      
      {/* Card Content - Super Compact */}
      <div className={`w-full bg-white rounded-xl shadow-sm border transition-all duration-300 overflow-hidden ${isExpanded ? 'border-gray-300' : 'border-gray-100 hover:border-gray-300'}`}>
        
        {/* Header - Clickable for Accordion */}
        <div 
          onClick={() => setIsExpanded(!isExpanded)}
          className="p-3.5 cursor-pointer hover:bg-gray-50 transition-colors select-none flex items-center justify-between"
        >
          <div className="flex-1">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-1.5">
              <div className="flex items-center gap-2">
                <span className={`px-2 py-0.5 rounded text-[11px] font-bold tracking-wide transition-colors ${isExpanded ? `${item.bgColor} ${item.textColor}` : 'bg-gray-100 text-gray-500'}`}>
                  {item.version}
                </span>
                {item.status && (
                  <span className="px-2 py-0.5 bg-blue-50 text-blue-600 rounded text-[11px] font-bold tracking-wide">
                    {t('changelog.statusLatest')}
                  </span>
                )}
              </div>
              <div className="text-[11px] font-medium text-gray-400 flex items-center gap-1.5">
                <Calendar size={12} />
                {t(item.dateKey)}
              </div>
            </div>
            <h3 className={`text-[14.5px] font-bold transition-colors ${isExpanded ? 'text-gray-800' : 'text-gray-600'}`}>{t(item.titleKey)}</h3>
          </div>
          
          <div className="pl-4 text-gray-400 shrink-0">
            <ChevronDown size={18} className={`transition-transform duration-300 ${isExpanded ? 'rotate-180 text-gray-600' : ''}`} />
          </div>
        </div>

        {/* Collapsible Content - Padat tanpa jarak kosong */}
        <div className={`transition-all duration-300 ease-in-out ${isExpanded ? 'max-h-[5000px] opacity-100' : 'max-h-0 opacity-0'}`}>
          <div className="p-3.5 pt-0 border-t border-gray-50 bg-white">
            <ul className="space-y-3 mt-3">
              {item.changes.map((change, idx) => (
                <li key={idx} className="flex flex-col gap-0.5 text-sm">
                  
                  {/* Point Title */}
                  <div className="flex items-start gap-2">
                    <CheckCircle className={`w-[14px] h-[14px] mt-[2px] shrink-0 ${item.textColor}`} strokeWidth={2.5} />
                    <span className="font-bold text-gray-800 text-[13.5px] leading-snug">{t(change.titleKey)}</span>
                  </div>
                  
                  {/* Point Detail */}
                  {change.detailKey && (
                    <p className="pl-[22px] text-gray-600 text-[12.5px] leading-relaxed">
                      {t(change.detailKey)}
                    </p>
                  )}

                  {/* Sub Items (List di dalam list) */}
                  {change.subItemKeys && change.subItemKeys.length > 0 && (
                    <ul className="pl-[22px] mt-0.5 space-y-0.5 list-none text-gray-600 text-[12.5px]">
                      {change.subItemKeys.map((subKey) => (
                        <li key={subKey} className="leading-relaxed flex items-start gap-1.5">
                          <span className="text-gray-400 text-[9px] mt-1 shrink-0">●</span>
                          <span>{t(subKey)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  
                  {/* Media Buttons (Grid untuk Gambar & Video) */}
                  <div className="pl-[22px] mt-1.5 flex flex-wrap gap-2">
                    
                    {/* Gambar Trigger Button */}
                    {change.gdriveImage && !activeImage && (
                      <button 
                        onClick={(e) => { e.stopPropagation(); setActiveImage(change.gdriveImage!); setActiveVideo(null); }}
                        className="group flex items-center gap-1.5 px-2.5 py-1 bg-gray-50 hover:bg-gray-100 border border-gray-200 hover:border-gray-300 rounded-md transition-all shadow-sm active:scale-95 text-gray-700 font-semibold text-[11px]"
                      >
                        <ImageIcon size={13} className="text-gray-500 group-hover:text-blue-500 transition-colors" />
                        <span>{t('changelog.visualPreview')}</span>
                      </button>
                    )}

                    {/* Video Trigger Button */}
                    {change.videoLink && !activeVideo && (
                      <button 
                        onClick={(e) => { e.stopPropagation(); setActiveVideo(change.videoLink!); setActiveImage(null); }}
                        className="group flex items-center gap-1.5 px-2.5 py-1 bg-blue-50 hover:bg-blue-100 border border-blue-200 hover:border-blue-300 rounded-md transition-all shadow-sm active:scale-95 text-blue-700 font-semibold text-[11px]"
                      >
                        <PlayCircle size={13} className="text-blue-500 group-hover:text-blue-600" />
                        <span>{t('changelog.watchDemo')}</span>
                      </button>
                    )}
                  </div>

                  {/* Render Embedded Image (INLINE VIEW VIA IFRAME) - [SOLUSI PASTI JALAN] */}
                  {activeImage === change.gdriveImage && (
                    <div className="pl-[22px] mt-2 animate-in fade-in slide-in-from-top-2">
                      <div className="flex items-center justify-between bg-gray-50 text-gray-700 border border-gray-200 px-3 py-1.5 rounded-t-lg">
                        <span className="text-[11px] font-semibold flex items-center gap-2">
                          <ImageIcon size={13} className="text-blue-500"/> {t('changelog.visualPreview')}
                        </span>
                        <button onClick={() => setActiveImage(null)} className="text-gray-400 hover:text-gray-700 p-0.5 rounded-md transition-colors bg-white border border-gray-200 shadow-sm">
                          <X size={13} />
                        </button>
                      </div>
                      <div className="relative w-full h-[50vh] min-h-[300px] bg-gray-100 rounded-b-lg overflow-hidden border-x border-b border-gray-200 shadow-sm flex justify-center">
                        <iframe 
                          src={getDriveImageUrl(activeImage)} 
                          className="w-full h-full border-0"
                          allow="autoplay; fullscreen"
                          allowFullScreen
                        ></iframe>
                      </div>
                    </div>
                  )}

                  {/* Render Embedded Video Terbuka (INLINE VIEW) */}
                  {activeVideo === change.videoLink && (
                    <div className="pl-[22px] mt-2 animate-in fade-in slide-in-from-top-2">
                      <div className="flex items-center justify-between bg-slate-900 text-white px-3 py-1.5 rounded-t-lg">
                        <span className="text-[11px] font-semibold flex items-center gap-2">
                          <PlayCircle size={13} className="text-red-500"/> {t('changelog.demoPlayer')}
                        </span>
                        <button onClick={() => setActiveVideo(null)} className="text-gray-400 hover:text-white p-0.5 rounded-md transition-colors bg-white/10 hover:bg-white/20">
                          <X size={13} />
                        </button>
                      </div>
                      <div className="relative w-full aspect-video bg-black rounded-b-lg overflow-hidden border border-slate-900 shadow-sm">
                        <iframe 
                          src={getEmbedVideoUrl(activeVideo)} 
                          className="absolute inset-0 w-full h-full border-0"
                          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen"
                          allowFullScreen
                        ></iframe>
                      </div>
                    </div>
                  )}

                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
};