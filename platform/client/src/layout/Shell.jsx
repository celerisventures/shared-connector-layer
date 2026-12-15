import { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { SampleBanner } from "../components/SampleBanner.jsx";
import { TopBar } from "./TopBar.jsx";
import { Sidebar } from "./Sidebar.jsx";

export function Shell({ sampleMode }) {
  const [collapsed, setCollapsed] = useState(false);
  const location = useLocation();

  return (
    <div className="shell">
      <TopBar onToggleSidebar={() => setCollapsed((c) => !c)} />
      <SampleBanner visible={sampleMode} />
      <div className="shell__body">
        <Sidebar pathname={location.pathname} collapsed={collapsed} />
        <main className="shell__main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
