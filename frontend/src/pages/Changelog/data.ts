import { ChangelogEntry } from './types';

export const changelogData: ChangelogEntry[] = [
  {
    version: 'v3.5.0',
    status: 'latest',
    dateKey: 'changelog.date.may2026',
    titleKey: 'changelog.entry.v350.title',
    color: 'bg-red-500',
    bgColor: 'bg-red-50',
    textColor: 'text-red-600',
    changes: [
      {
        titleKey: 'changelog.entry.v350.change1.title',
        detailKey: 'changelog.entry.v350.change1.detail',
        subItemKeys: [
          'changelog.entry.v350.change1.sub1',
          'changelog.entry.v350.change1.sub2',
          'changelog.entry.v350.change1.sub3',
        ],
      },
      {
        titleKey: 'changelog.entry.v350.change2.title',
        detailKey: 'changelog.entry.v350.change2.detail',
      },
      {
        titleKey: 'changelog.entry.v350.change3.title',
        detailKey: 'changelog.entry.v350.change3.detail',
        subItemKeys: [
          'changelog.entry.v350.change3.sub1',
          'changelog.entry.v350.change3.sub2',
          'changelog.entry.v350.change3.sub3',
        ],
      }
    ],
  },
  {
    version: 'v3.0.1',
    dateKey: 'changelog.date.february2026',
    titleKey: 'changelog.entry.v301.title',
    color: 'bg-purple-500',
    bgColor: 'bg-purple-50',
    textColor: 'text-purple-600',
    changes: [
      { titleKey: 'changelog.entry.v301.change1.title' },
      { titleKey: 'changelog.entry.v301.change2.title' },
      { titleKey: 'changelog.entry.v301.change3.title' },
      { titleKey: 'changelog.entry.v301.change4.title' },
      { titleKey: 'changelog.entry.v301.change5.title' },
    ],
  },
  {
    version: 'v1.9.0',
    dateKey: 'changelog.date.january2026',
    titleKey: 'changelog.entry.v190.title',
    color: 'bg-blue-500',
    bgColor: 'bg-blue-50',
    textColor: 'text-blue-600',
    changes: [
      { titleKey: 'changelog.entry.v190.change1.title' },
      { titleKey: 'changelog.entry.v190.change2.title' },
      { titleKey: 'changelog.entry.v190.change3.title' },
      { titleKey: 'changelog.entry.v190.change4.title' },
    ],
  },
  {
    version: 'v1.7.1',
    dateKey: 'changelog.date.december2025',
    titleKey: 'changelog.entry.v171.title',
    color: 'bg-emerald-500',
    bgColor: 'bg-emerald-50',
    textColor: 'text-emerald-600',
    changes: [
      { titleKey: 'changelog.entry.v171.change1.title' },
      { titleKey: 'changelog.entry.v171.change2.title' },
    ],
  },
  {
    version: 'v1.7.0',
    dateKey: 'changelog.date.november2025',
    titleKey: 'changelog.entry.v170.title',
    color: 'bg-amber-500',
    bgColor: 'bg-amber-50',
    textColor: 'text-amber-600',
    changes: [
      { titleKey: 'changelog.entry.v170.change1.title' },
      { titleKey: 'changelog.entry.v170.change2.title' },
    ],
  },
  {
    version: 'v1.6.0',
    dateKey: 'changelog.date.october2025',
    titleKey: 'changelog.entry.v160.title',
    color: 'bg-rose-500',
    bgColor: 'bg-rose-50',
    textColor: 'text-rose-600',
    changes: [
      { titleKey: 'changelog.entry.v160.change1.title' },
      { titleKey: 'changelog.entry.v160.change2.title' },
    ],
  },
];
