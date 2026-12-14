import type { UsageReport, UsageService } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { ago, fullDate, resetsIn } from "../lib/format";
import { errorText, useHub } from "../lib/hub";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";
import { LeftControl, SetupNotice } from "./UsageExtras";

function money(value: number): string {
  return value >= 0.01 || value === 0 ? `$${value.toFixed(2)}` : `$${value.toFixed(4)}`;
}

function amount(value: number, unit: string): string {
  if (unit === "seconds") return value >= 120 ? `${(value / 60).toFixed(1)} min` : `${Math.round(value)} s`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M ${unit}`;
  if (value >= 10_000) return `${Math.round(value / 1000)}k ${unit}`;
  return `${Math.round(value)} ${unit}`;
}

function headlineFor(s: UsageService): string {
  if ((s.id === "openrouter" || s.id === "fireworks") && s.provider?.month != null) {
    return money(Number(s.provider.month));
  }
  if (s.month.cost != null) return money(s.month.cost);
  return amount(s.month.units, s.unit);
}

function statusTone(status: string): string {
  if (status === "out") return "fail";
  if (status === "near") return "warn";
  if (status === "off") return "muted";
  return "good";
}

function Sparkline({ history }: { history: { day: string; value: number }[] }) {
  if (!history.length) return null;
  const max = Math.max(...history.map((d) => d.value), 1e-6);
  return (
    <div className="sparkline" aria-label="14 day activity">
      {history.map((d) => {
        const pct = d.value > 0 ? Math.max(8, Math.round((d.value / max) * 100)) : 3;
        return <span key={d.day} className={`sparkbar ${d.value > 0 ? "lit" : ""}`} style={{ height: `${pct}%` }} title={`${d.day}: ${d.value}`} />;
      })}
    </div>
  );
}

export function Usage() {
  const { hub } = useHub();
  const toast = useToast();
  const [report, setReport] = useState<UsageReport | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    hub.usage().then(
      (data) => {
        setReport(data);
        setLoading(false);
      },
      (e) => {
        setLoading(false);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, toast]);

  useEffect(load, [load]);

  // Reset times count down while the page is open.
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 30_000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Usage and limits</h1>
        <button type="button" className="button" onClick={load} disabled={loading}>
          <Icon name="retry" size={14} /> {loading ? "Refreshing" : "Refresh"}
        </button>
      </header>

      {!report ? (
        <div className="empty-card">Loading usage report</div>
      ) : (
        <>
          <div className="usage-grid">
            {report.services.map((s) => (
              <article key={s.id} className="nod-card usage-card">
                <div className="nod-card-head">
                  <h2 title={s.does}>{s.name}</h2>
                  <span className={`status-pill ${statusTone(s.status)}`}>{s.status}</span>
                </div>

                <div className="usage-figure-row">
                  <div className="usage-figure">{headlineFor(s)}</div>
                  <div className="usage-today">
                    Today: {s.today.calls} calls
                    {s.balance ? ` · ${s.balance.unit === "usd" ? money(s.balance.value) : `${Math.round(s.balance.value).toLocaleString("en-GB")} ${s.balance.unit}`} left` : ""}
                  </div>
                </div>

                {s.limits.length > 0 ? (
                  <div className="limit-list">
                    {s.limits.map((lim, i) => {
                      const pct = Math.min(100, Math.max(0, Math.round((lim.fraction ?? 0) * 100)));
                      const tone = lim.renews ? "good" : pct >= 90 ? "fail" : pct >= 75 ? "warn" : "good";
                      const resets = resetsIn(lim.resets_at, now);
                      return (
                        <div key={i} className="limit-row" title={lim.note || undefined}>
                          <div className="limit-head">
                            <span>{lim.label}</span>
                            <span className="limit-figures">
                              {resets ? (
                                <span className="limit-resets" title={fullDate(lim.resets_at!)}>
                                  {resets}
                                </span>
                              ) : null}
                              <span className="mono">{pct}%</span>
                            </span>
                          </div>
                          <div className="limit-track">
                            <div className={`limit-fill ${tone}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : null}

                {s.figure ? (
                  <LeftControl
                    figure={s.figure}
                    name={s.name}
                    onSave={(value) => hub.setUsageLeft(s.id, value).then(() => (load(), true), () => false)}
                  />
                ) : null}

                {s.setup ? <SetupNotice problem={s.setup} onCheck={() => hub.checkUsage(s.id).then(() => (load(), true), () => false)} /> : null}

                <Sparkline history={s.history} />

                {s.models.length > 0 ? (
                  <div className="model-rows">
                    {s.models.slice(0, 4).map((m) => (
                      <div key={m.model} className="model-row">
                        <span className="mono model-name">{m.model}</span>
                        <span className="muted-text">
                          {m.calls} calls{m.cost != null ? ` · ${money(m.cost)}` : ""}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : null}

                <footer className="usage-note">
                  {s.source_note}
                  {s.checked ? ` Checked ${ago(s.checked, now)}.` : ""}
                </footer>
              </article>
            ))}
          </div>

          {report.free.length > 0 ? (
            <section className="nod-card">
              <h2 className="section-mini-title">Local and free services</h2>
              <div className="free-grid">
                {report.free.map((f) => (
                  <div key={f.name} className="free-item">
                    <strong>{f.name}</strong>
                    <span>{f.why}</span>
                  </div>
                ))}
              </div>
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}
