import React, { Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthProvider";
import { RequireAdmin } from "./auth/RequireAdmin";
import { LoadingScreen, RequireAuth } from "./auth/RequireAuth";
import { ConsentModal } from "./components/ConsentModal";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Layout } from "./components/Layout";
import { ToastProvider } from "./components/Toast";
import { ThemeProvider } from "./theme/ThemeProvider";
import { CataloguePage } from "./pages/CataloguePage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { AboutPage } from "./pages/AboutPage";
import { HelpPage } from "./pages/HelpPage";
import { LegalPage } from "./pages/LegalPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { useT } from "./i18n/I18nProvider";

// Découpage de code : le back-office (utilisé par une poignée de personnes)
// est chargé dynamiquement plutôt que d'alourdir le paquet initial.
const ViewerPage = React.lazy(() => import("./pages/ViewerPage").then((m) => ({ default: m.ViewerPage })));
const ProfilePage = React.lazy(() => import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage })));
const EntrainementPage = React.lazy(() => import("./pages/EntrainementPage").then((m) => ({ default: m.EntrainementPage })));
const SubscribePage = React.lazy(() => import("./pages/SubscribePage").then((m) => ({ default: m.SubscribePage })));
const AdminHelpPage = React.lazy(() => import("./pages/AdminHelpPage").then((m) => ({ default: m.AdminHelpPage })));
const AdminPage = React.lazy(() => import("./pages/AdminPage").then((m) => ({ default: m.AdminPage })));

function KickoutBanner() {
  const t = useT();
  const { kickoutMessage, clearKickoutMessage } = useAuth();
  if (!kickoutMessage) return null;
  return (
    <div className="fixed inset-x-0 top-0 z-50 flex items-center justify-between bg-correction px-4 py-2 text-sm text-paper">
      <span>{kickoutMessage}</span>
      <button onClick={clearKickoutMessage} className="underline">
        {t("common.close")}
      </button>
    </div>
  );
}

/**
 * Navigation publique depuis la refonte multi-classes :
 * - `/` : accueil (niveau → classe) et recherche globale — SANS connexion ;
 * - `/secondaire/:classe` : catalogue filtrable d'une classe — public ;
 * - `/catalogue?q=` : résultats de recherche globale — public ;
 * - `/epreuve/:id` : lecteur — PUBLIC pour les épreuves gratuites (mode
 *   visiteur ; les épreuves payantes renvoient vers la connexion) ;
 * - `/abonnement` : grille des forfaits — publique, la souscription exige
 *   elle un compte ;
 * - `/connexion` : page de connexion ;
 *   - `/profil` : connexion requise ;
 *   - `/admin` : réservé aux comptes de la liste blanche admin (RequireAdmin).
 */
export default function App() {
  const t = useT();
  return (
    <ThemeProvider>
      <ToastProvider>
        <ErrorBoundary>
          <AuthProvider>
            <KickoutBanner />
            <ConsentModal />
            <Suspense fallback={<LoadingScreen />}>
            <Routes>
              {/* Routes avec Layout commun (Outlet) */}
              <Route element={<Layout />}>
                <Route path="/" element={<HomePage />} />
                <Route path="/secondaire/:classe" element={<CataloguePage />} />
                <Route path="/catalogue" element={<CataloguePage />} />
                <Route path="/epreuve/:id" element={<ViewerPage />} />
                <Route path="/entrainement" element={<EntrainementPage />} />
                <Route path="/abonnement" element={<SubscribePage />} />
              </Route>

              {/* Routes sans Layout */}
              <Route path="/connexion" element={<LoginPage />} />

              {/* Routes protégées auth avec Layout */}
              <Route element={<RequireAuth><Layout /></RequireAuth>}>
                <Route path="/profil" element={<ProfilePage />} />
              </Route>

              {/* Admin : RequireAdmin + Layout + Suspense */}
              <Route
                path="/admin"
                element={
                  <RequireAdmin>
                    <Layout>
                      <Suspense fallback={<p className="text-sm text-slate">{t("common.loading")}</p>}>
                        <AdminPage />
                      </Suspense>
                    </Layout>
                  </RequireAdmin>
                }
              />

              <Route path="/aide" element={<Layout><HelpPage /></Layout>} />
              <Route
                path="/aide/admin"
                element={
                  <RequireAdmin>
                    <Layout>
                      <Suspense fallback={<p className="text-sm text-slate">{t("common.loading")}</p>}>
                        <AdminHelpPage />
                      </Suspense>
                    </Layout>
                  </RequireAdmin>
                }
              />
              <Route path="/a-propos" element={<Layout><AboutPage /></Layout>} />
              <Route path="/confidentialite" element={<Layout><LegalPage kind="privacy" /></Layout>} />
              <Route path="/conditions" element={<Layout><LegalPage kind="terms" /></Layout>} />
              <Route path="*" element={<Layout><NotFoundPage /></Layout>} />
            </Routes>
          </Suspense>
          </AuthProvider>
        </ErrorBoundary>
      </ToastProvider>
    </ThemeProvider>
  );
}
