import { defaultMessages, type MessageKey } from './messages/default';
import { enMessages } from './messages/en';
import { idMessages } from './messages/id';

export type { MessageKey } from './messages/default';

export type Locale = 'default' | 'en' | 'id';
export type TranslateVars = Record<string, string | number>;
export type TFunction = (key: MessageKey, vars?: TranslateVars) => string;

export const DEFAULT_LOCALE: Locale = 'default';
export const LOCALE_STORAGE_KEY = 'xrai.locale';
export const LOCALE_OPTIONS: ReadonlyArray<{ value: Locale; label: string }> = [
  { value: 'default', label: 'Default' },
  { value: 'en', label: 'English' },
  { value: 'id', label: 'Bahasa Indonesia' },
];

const messages: Record<Locale, Record<MessageKey, string>> = {
  default: defaultMessages,
  en: enMessages,
  id: idMessages,
};

export function isLocale(value: unknown): value is Locale {
  return value === 'default' || value === 'en' || value === 'id';
}

export function getStoredLocale(): Locale {
  try {
    const stored = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return isLocale(stored) ? stored : DEFAULT_LOCALE;
  } catch {
    return DEFAULT_LOCALE;
  }
}

export function persistLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  } catch {
    // Persisting the locale is best-effort; the session keeps working.
  }
}

export function applyDocumentLanguage(locale: Locale): void {
  document.documentElement.lang = locale === 'id' ? 'id' : 'en';
}

export function formatMessage(template: string, vars?: TranslateVars): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match,
  );
}

export function translate(
  locale: Locale,
  key: MessageKey,
  vars?: TranslateVars,
): string {
  const template = messages[locale]?.[key] ?? defaultMessages[key];
  return formatMessage(template, vars);
}
