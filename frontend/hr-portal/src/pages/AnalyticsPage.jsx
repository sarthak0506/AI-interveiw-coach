import { PowerBIEmbed } from "powerbi-client-react";
import { models } from "powerbi-client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";

export default function AnalyticsPage() {
  const [embed, setEmbed] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [reportLoaded, setReportLoaded] = useState(false);
  const reportRef = useRef(null);

  const loadEmbed = useCallback(async () => {
    setLoading(true);
    setError("");
    setReportLoaded(false);
    try {
      setEmbed(await fetchJson("/analytics/powerbi/embed"));
    } catch (requestError) {
      setEmbed(null);
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEmbed();
  }, [loadEmbed]);

  const refreshToken = useCallback(async () => {
    try {
      const refreshed = await fetchJson("/analytics/powerbi/embed");
      await reportRef.current?.setAccessToken(refreshed.accessToken);
    } catch {
      setError("Your Power BI session expired. Refresh the report to reconnect.");
    }
  }, []);

  const embedConfig = useMemo(() => embed && ({
    type: "report",
    id: embed.reportId,
    embedUrl: embed.embedUrl,
    accessToken: embed.accessToken,
    tokenType: models.TokenType.Embed,
    settings: {
      panes: {
        filters: { visible: false },
        pageNavigation: { visible: true },
      },
    },
  }), [embed]);

  const eventHandlers = useMemo(() => new Map([
    ["loaded", () => setReportLoaded(true)],
    ["error", () => setError("Power BI could not load this report. Check the report permissions and embed configuration.")],
    ["tokenExpired", () => void refreshToken()],
  ]), [refreshToken]);

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Practice analytics</h1>
          <p className="mt-1 text-sm text-slate-600">Review your interview practice trends and rubric scores.</p>
        </div>
        {!loading && <button type="button" onClick={() => void loadEmbed()} className="btn-secondary">Refresh report</button>}
      </div>

      {loading && <div role="status" className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">Connecting to Power BI…</div>}
      {error && <div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">
        <p className="font-semibold">Analytics report unavailable</p>
        <p className="mt-1">{error}</p>
        {error.includes("not configured") && <p className="mt-3">Set the Power BI tenant, app, workspace, report, and RLS settings in <code>backend/.env</code>, then restart the backend.</p>}
      </div>}
      {embedConfig && <section aria-label="Power BI practice analytics" className="min-h-[640px] overflow-hidden rounded-xl border border-slate-200 bg-white">
        {!reportLoaded && <p role="status" className="p-4 text-sm text-slate-500">Loading report…</p>}
        <PowerBIEmbed
          embedConfig={embedConfig}
          eventHandlers={eventHandlers}
          getEmbeddedComponent={(component) => { reportRef.current = component; }}
          cssClassName="h-[640px] w-full"
        />
      </section>}
    </AppShell>
  );
}
