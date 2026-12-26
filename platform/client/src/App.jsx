import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext.jsx";
import { RequireAuth } from "./auth/RequireAuth.jsx";
import { Shell } from "./layout/Shell.jsx";
import { SIDEBAR_ITEMS } from "./layout/nav.js";
import Login from "./pages/Login.jsx";
import ConnectedApps from "./pages/ConnectedApps.jsx";
import ToolProducts from "./pages/ToolProducts.jsx";
import ToolDetail from "./pages/ToolDetail.jsx";
import Connected from "./pages/Connected.jsx";
import Credentials from "./pages/Credentials.jsx";
import Variables from "./pages/Variables.jsx";
import ApiKeys from "./pages/ApiKeys.jsx";
import Placeholder from "./pages/Placeholder.jsx";
import Workflows from "./pages/Workflows.jsx";
import WorkflowEditor from "./pages/WorkflowEditor.jsx";
import WorkflowBlocks from "./pages/WorkflowBlocks.jsx";

function sampleDataEnabled() {
  return import.meta.env.VITE_SAMPLE_DATA === "true";
}

const REAL_PAGES = new Set([
  "connected-apps",
  "credentials",
  "variables",
  "api-keys",
  "workflows",
  "workflow-blocks",
]);

function AppRoutes() {
  const sampleMode = sampleDataEnabled();
  const placeholderRoutes = SIDEBAR_ITEMS.filter((i) => !REAL_PAGES.has(i.id));

  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      {/* The editor takes the whole window: no top bar, no sidebar. */}
      <Route
        path="/workflows/:id"
        element={
          <RequireAuth>
            <WorkflowEditor />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <Shell sampleMode={sampleMode} />
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/connected-apps" replace />} />
        <Route path="/connected-apps" element={<ConnectedApps />} />
        <Route path="/connected-apps/:connector" element={<ToolProducts />} />
        <Route path="/connected-apps/:connector/accounts" element={<ToolDetail />} />
        <Route path="/credentials" element={<Credentials />} />
        <Route path="/variables" element={<Variables />} />
        <Route path="/api-keys" element={<ApiKeys />} />
        <Route path="/workflows" element={<Workflows />} />
        <Route path="/workflow-blocks" element={<WorkflowBlocks />} />
        <Route path="/connected" element={<Connected />} />
        <Route path="/activity" element={<Navigate to="/connected-apps" replace />} />
        {placeholderRoutes.map((item) => (
          <Route
            key={item.id}
            path={item.path}
            element={<Placeholder title={item.label} />}
          />
        ))}
      </Route>
      <Route path="*" element={<Navigate to="/connected-apps" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  );
}
