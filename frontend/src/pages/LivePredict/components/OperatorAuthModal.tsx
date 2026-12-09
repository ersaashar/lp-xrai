import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ShieldCheck } from 'lucide-react';
import { buildApiUrl } from '../../../lib/api';
import { useAppStore } from '../../../stores/useAppStore';
import { useT } from '../../../i18n/useT';
import type { MessageKey } from '../../../i18n';

interface AuthInitResponse {
  flow?: 'needs_enrollment' | 'needs_verification';
  enrollment_token?: string;
  qr_code_data_url?: string;
  otpauth_url?: string;
}

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const payload = await response.json();
    if (typeof payload?.detail === 'string' && payload.detail.trim()) {
      return payload.detail;
    }
  } catch {
    // no-op
  }
  return 'upstream_unavailable';
}

const AUTH_ERROR_KEYS: Record<string, MessageKey> = {
  invalid_code: 'auth.invalidCode',
  upstream_unavailable: 'auth.upstreamUnavailable',
  operator_not_found: 'auth.operatorNotFound',
  middleware_not_configured: 'settings.cloud.environmentMissing',
};

export function OperatorAuthModal() {
  const {
    picName,
    authVerifiedForPic,
    markAuthVerified,
    clearPicName,
    setIsEditingPic,
    authMode,
  } = useAppStore();
  const t = useT();
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flow, setFlow] = useState<'needs_enrollment' | 'needs_verification' | null>(null);
  const [code, setCode] = useState('');
  const [enrollmentToken, setEnrollmentToken] = useState<string | null>(null);
  const [qrPayload, setQrPayload] = useState<string | null>(null);
  const lastAttemptedCodeRef = useRef<string>('');
  const requiresAuth = useMemo(() => {
    if (authMode === 'disabled') return false;
    if (!picName || !picName.trim()) return false;
    return authVerifiedForPic !== picName;
  }, [authMode, picName, authVerifiedForPic]);

  useEffect(() => {
    if (!requiresAuth || !picName) return;

    let cancelled = false;
    const initFlow = async () => {
      setLoading(true);
      setError(null);
      setCode('');
      lastAttemptedCodeRef.current = '';
      setFlow(null);
      setEnrollmentToken(null);
      try {
        const response = await fetch(buildApiUrl('/api/auth/operator/init'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: picName }),
        });
        if (!response.ok) {
          throw new Error(await extractErrorDetail(response));
        }
        const data = (await response.json()) as AuthInitResponse;
        if (cancelled) return;
        const nextFlow =
          data.flow === 'needs_enrollment' ? 'needs_enrollment' : 'needs_verification';
        setFlow(nextFlow);
        setEnrollmentToken(data.enrollment_token || null);
        setQrPayload(data.qr_code_data_url || data.otpauth_url || null);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : 'upstream_unavailable');
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    initFlow();
    return () => {
      cancelled = true;
    };
  }, [requiresAuth, picName]);

  const runVerify = useCallback(
    async (codeToVerify?: string) => {
      if (!picName) return;

      const targetCode = (codeToVerify ?? code).trim();
      if (targetCode.length !== 6) {
        setError('invalid_code');
        return;
      }

      lastAttemptedCodeRef.current = targetCode;
      setSubmitting(true);
      setError(null);
      try {
        const endpoint =
          flow === 'needs_enrollment'
            ? '/api/auth/operator/enroll/verify'
            : '/api/auth/operator/verify';
        const payload: Record<string, string> = { name: picName, code: targetCode };
        if (flow === 'needs_enrollment' && enrollmentToken) {
          payload.enrollment_token = enrollmentToken;
        }

        const response = await fetch(buildApiUrl(endpoint), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!response.ok) {
          throw new Error(await extractErrorDetail(response));
        }

        lastAttemptedCodeRef.current = '';
        markAuthVerified(picName);
        setCode('');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'upstream_unavailable');
      } finally {
        setSubmitting(false);
      }
    },
    [picName, code, flow, enrollmentToken, markAuthVerified],
  );

  const handleVerify = async (event: React.FormEvent) => {
    event.preventDefault();
    await runVerify();
  };

  useEffect(() => {
    const cleanCode = code.trim();
    if (loading || submitting) return;
    if (!flow) return;
    if (cleanCode.length !== 6) return;
    if (lastAttemptedCodeRef.current === cleanCode) return;
    void runVerify(cleanCode);
  }, [code, flow, loading, submitting, runVerify]);

  const handleChangeAccount = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const response = await fetch(buildApiUrl('/api/config'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_info: { pic_name: null } }),
      });
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      clearPicName();
      setCode('');
      setIsEditingPic(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'upstream_unavailable');
    } finally {
      setSubmitting(false);
    }
  };

  const errorText = error
    ? AUTH_ERROR_KEYS[error]
      ? t(AUTH_ERROR_KEYS[error])
      : error
    : null;

  if (!requiresAuth) return null;

  return (
    <div className="fixed inset-0 z-[10000] flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="w-full max-w-md mx-4 bg-white rounded-2xl border border-slate-100 shadow-2xl p-6 text-slate-900">
        <button
          type="button"
          onClick={handleChangeAccount}
          disabled={submitting}
          className="inline-flex items-center gap-1 text-sm font-semibold text-slate-600 hover:text-slate-800 mb-3"
        >
          <ArrowLeft size={16} />
          {t('auth.back')}
        </button>
        <div className="flex items-center gap-3 mb-5">
          <div className="w-10 h-10 rounded-xl bg-red-50 text-red-600 border border-red-100 flex items-center justify-center">
            <ShieldCheck size={18} />
          </div>
          <div>
            <p className="text-lg font-extrabold">{t('auth.title')}</p>
            <p className="text-xs text-slate-500">
              {t('auth.selectedPic', { name: picName ?? '' })}
            </p>
          </div>
        </div>

        {loading ? (
          <div className="text-sm text-slate-500">{t('auth.preparing')}</div>
        ) : (
          <form onSubmit={handleVerify} className="space-y-4">
            {flow === 'needs_enrollment' && (
              <div className="space-y-3">
                <p className="text-sm text-slate-600">
                  {t('auth.enrollmentHint')}
                </p>
                {qrPayload ? (
                  qrPayload.startsWith('data:image') ? (
                    <img
                      src={qrPayload}
                      alt={t('auth.qrAlt')}
                      className="mx-auto w-44 h-44 border rounded-lg"
                    />
                  ) : (
                    <div className="text-xs break-all bg-slate-50 border border-slate-200 p-2 rounded">
                      {qrPayload}
                    </div>
                  )
                ) : (
                  <div className="text-xs text-amber-700 bg-amber-50 border border-amber-200 p-2 rounded">
                    {t('auth.qrUnavailable')}
                  </div>
                )}
              </div>
            )}

            <div className="space-y-2">
              <label className="block text-[13px] font-bold text-slate-700">
                {t('auth.codeLabel')}
              </label>
              <input
                type="text"
                value={code}
                onChange={(ev) => {
                  const val = ev.target.value.replace(/[^0-9]/g, '').slice(0, 6);
                  setCode(val);
                  if (val !== lastAttemptedCodeRef.current) {
                    setError(null);
                  }
                }}
                inputMode="numeric"
                placeholder="123456"
                className="w-full px-4 py-3 rounded-xl border border-slate-200 focus:ring-[3px] focus:ring-red-500/20 focus:border-red-500 outline-none"
                disabled={submitting}
              />
            </div>

            {errorText && (
              <div className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                {errorText}
              </div>
            )}

            <div className="flex items-center justify-end">
              <button
                type="submit"
                disabled={submitting || code.trim().length !== 6}
                className="bg-red-600 hover:bg-red-700 text-white font-bold py-2.5 px-5 rounded-xl disabled:opacity-50"
              >
                {submitting ? t('auth.verifying') : t('auth.verify')}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
