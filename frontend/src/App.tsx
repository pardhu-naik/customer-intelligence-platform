import { useEffect, useState } from "react";
import { fetchHealth } from "./api/client";
import { StatusBadge } from "./components/StatusBadge";
import { BusinessTab } from "./tabs/BusinessTab";
import { ModelTab } from "./tabs/ModelTab";
import { PredictTab } from "./tabs/PredictTab";
import type { HealthResponse } from "./types/api";

type TabId = "business" | "model" | "predict";

const TABS: { id: TabId; label: string }[] = [
  { id: "business", label: "Business Analytics" },
  { id: "model", label: "Model Diagnostics" },
  { id: "predict", label: "Predict Risk" },
];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("business");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (!active) return;
        setHealth(res);
        setOffline(false);
      })
      .catch(() => {
        if (!active) return;
        setHealth(null);
        setOffline(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Customer Intelligence Platform</h1>
          <p className="subtitle">
            Olist Brazilian E-Commerce · Analytics, ML Diagnostics &amp; Live
            Scoring
          </p>
        </div>
        <StatusBadge health={health} offline={offline} />
      </header>

      <nav className="tab-bar" role="tablist" aria-label="Dashboard sections">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            className={`tab-btn ${activeTab === tab.id ? "active" : ""}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      <main>
        {activeTab === "business" && <BusinessTab />}
        {activeTab === "model" && <ModelTab />}
        {activeTab === "predict" && <PredictTab />}
      </main>
    </div>
  );
}
