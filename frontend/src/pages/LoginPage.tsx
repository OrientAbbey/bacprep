import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { Logo } from "../components/Logo";
import { useAuth } from "../auth/AuthProvider";
import { LanguageSwitcher } from "../i18n/LanguageSwitcher";
import { useT } from "../i18n/I18nProvider";
import { ConnectivityIndicator } from "../components/ConnectivityIndicator";
import { Spinner } from "../components/Spinner";
import { messageErreur } from "../lib/erreurs";

interface AuthConfig {
  mode: "mock" | "google";
  google_client_id: string | null;
}

export function LoginPage() {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [configError, setConfigError] = useState(false);
  const [email, setEmail] = useState("");
  const [nom, setNom] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { loginMock, loginGoogle, user } = useAuth();
  const t = useT();
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  // Après connexion : retourne à la page d'origine si elle exigeait une
  // authentification (transmise par RequireAuth), accueil sinon.
  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/";

  const fetchConfig = useCallback(() => {
    setConfigError(false);
    api.get<AuthConfig>("/api/auth/config")
      .then(setConfig)
      .catch(() => setConfigError(true));
  }, []);

  useEffect(() => {
    fetchConfig();
  }, [fetchConfig]);

  useEffect(() => {
    if (user) navigate(from, { replace: true });
  }, [user, navigate, from]);

  async function submitMock(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      await loginMock(email, nom);
      navigate(from);
    } catch (err) {
      setError(messageErreur(err, t, "login.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col bg-paper text-ink">
      <div className="absolute right-4 top-4 flex items-center gap-1">
        <ConnectivityIndicator />
        <LanguageSwitcher />
      </div>
      <div className="flex h-[3px] w-full" aria-hidden="true">
        <div className="flex-1 bg-valide" />
        <div className="flex-1 bg-highlight" />
        <div className="flex-1 bg-correction" />
      </div>

      <div className="flex flex-1 items-center justify-center px-4">
        <div className="w-full max-w-sm rounded-lg border border-ink-soft/15 bg-paper-raised p-8 text-center shadow-sm">
          <div className="mb-4 flex justify-center">
            <Logo size={56} />
          </div>
          <h1 className="font-serif-brand text-2xl">{t("login.title")}</h1>
          <p className="mt-1 mb-6 text-sm text-ink-soft">
            {t("login.subtitle")}
          </p>

          {!config && !configError && (
            <div className="skeleton h-10 w-full rounded-[2px]" role="status" aria-label={t("login.loading_config")} />
          )}

          {configError && (
            <div className="text-center">
              <p role="alert" className="text-sm text-correction">
                {t("login.server_unreachable")}
              </p>
              <button
                type="button"
                onClick={fetchConfig}
                className="mt-3 min-h-[44px] rounded-full border border-ink-soft/25 bg-paper-raised px-6 text-sm font-medium hover:opacity-80"
              >
                {t("common.retry")}
              </button>
            </div>
          )}

          {config?.mode === "google" && config.google_client_id && (
            <div className="flex justify-center">
              <GoogleSignInButton
                clientId={config.google_client_id}
                onCredential={(cred) => loginGoogle(cred).then(() => navigate(from))}
              />
            </div>
          )}

          {config?.mode === "mock" && (
            <form onSubmit={submitMock} className="space-y-3 text-left">
              <div>
                <label htmlFor="login-nom" className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("login.name")}</label>
                <input
                  id="login-nom"
                  autoComplete="name"
                  required
                  value={nom}
                  onChange={(e) => setNom(e.target.value)}
                  placeholder={t("login.name_placeholder")}
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? "login-error" : undefined}
                  className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
                />
              </div>
              <div>
                <label htmlFor="login-email" className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("login.email")}</label>
                <input
                  id="login-email"
                  autoComplete="email"
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={t("login.email_placeholder")}
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? "login-error" : undefined}
                  className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
                />
              </div>
              {error && <p id="login-error" role="alert" className="text-sm text-correction">{error}</p>}
              <button
                type="submit"
                disabled={busy}
                aria-busy={busy}
                className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-full bg-ink text-sm font-medium text-paper disabled:opacity-70"
              >
                {busy && <Spinner />}
                {busy ? t("login.signing_in") : t("login.submit")}
              </button>
              <p className="text-center text-xs text-slate">
                {t("login.demo_notice")}
              </p>
            </form>
          )}

          <p className="mt-6 text-xs text-slate">
            <Link to="/" className="underline hover:text-ink">
              {t("common.back_home")}
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
