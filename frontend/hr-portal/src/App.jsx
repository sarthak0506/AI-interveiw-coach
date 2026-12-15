import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import ProtectedRoute from "./components/ProtectedRoute";
import { useAuth } from "./context/AuthContext";
import CreateSessionPage from "./pages/CreateSessionPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import PracticePage from "./pages/PracticePage";
import RegisterPage from "./pages/RegisterPage";

// Pipecat (WebRTC) is only downloaded when a student opens the live interview.
const LiveInterviewPage = lazy(() => import("./pages/LiveInterviewPage"));

function HomeRedirect() {
  const { isAuthenticated } = useAuth();
  return <Navigate to={isAuthenticated ? "/dashboard" : "/login"} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/sessions/new" element={<CreateSessionPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/practice/:sessionId" element={<PracticePage />} />
        <Route path="/practice/:sessionId/live" element={<Suspense fallback={<p className="py-16 text-center text-sm text-slate-600">Opening the interview room…</p>}><LiveInterviewPage /></Suspense>} />
      </Route>
      <Route path="*" element={<HomeRedirect />} />
    </Routes>
  );
}
