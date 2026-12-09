import { useCallback } from 'react';
import { useAppStore } from '../stores/useAppStore';
import {
  translate,
  type MessageKey,
  type TranslateVars,
  type TFunction,
} from './index';

export function useT(): TFunction {
  const locale = useAppStore((state) => state.locale);
  return useCallback(
    (key: MessageKey, vars?: TranslateVars) => translate(locale, key, vars),
    [locale],
  );
}
