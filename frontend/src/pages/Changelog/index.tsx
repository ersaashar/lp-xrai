import React from 'react';
import { FileText } from 'lucide-react';
import { changelogData } from './data';
import { ChangelogItem } from './ChangelogItem';
import { useT } from '../../i18n/useT';

export default function ChangelogPage() {
  const t = useT();
  return (
    <div className="h-full overflow-y-auto bg-sidebar p-8 custom-scrollbar w-full">
      <div className="max-w-7xl mx-auto space-y-8">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-accent/10 text-accent flex items-center justify-center border border-accent/20 shrink-0">
            <FileText size={18} />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-text tracking-tight leading-none">{t('changelog.title')}</h1>
            <p className="text-sm text-gray-500 mt-1">
              {t('changelog.subtitle')}
            </p>
          </div>
        </div>
        <div className="relative border-l-2 border-slate-200 ml-[11px] pl-8 space-y-6 pt-4 pb-12">
          {changelogData.map((item) => (
            <ChangelogItem key={item.version} item={item} />
          ))}
        </div>
        
      </div>
    </div>
  );
}