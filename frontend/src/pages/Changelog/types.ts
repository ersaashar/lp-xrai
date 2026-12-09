import type { MessageKey } from '../../i18n';

export interface ChangelogChange {
  titleKey: MessageKey;
  detailKey?: MessageKey;
  subItemKeys?: MessageKey[];
  gdriveImage?: string;
  videoLink?: string;
}

export interface ChangelogEntry {
  version: string;
  status?: 'latest';
  dateKey: MessageKey;
  titleKey: MessageKey;
  color: string;
  bgColor: string;
  textColor: string;
  changes: ChangelogChange[];
}
