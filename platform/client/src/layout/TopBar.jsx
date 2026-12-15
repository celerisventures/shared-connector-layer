import { BrandMark } from "../components/BrandMark.jsx";
import { useAuth } from "../auth/AuthContext.jsx";

export function TopBar({ onToggleSidebar }) {
  const { user, logout } = useAuth();
  const label =
    user?.role === "super_admin"
      ? `${user.email} (Super admin)`
      : user
        ? `${user.email} (Client admin)`
        : "Guest";

  return (
    <header className="topbar">
      <div className="topbar__left">
        <BrandMark />
        <button
          type="button"
          className="topbar__menu"
          aria-label="Toggle sidebar"
          onClick={onToggleSidebar}
        >
          ☰
        </button>
      </div>
      <div className="topbar__right">
        <span className="topbar__user">{label}</span>
        {user ? (
          <button type="button" className="btn btn--ghost" onClick={() => logout()}>
            Sign out
          </button>
        ) : null}
      </div>
    </header>
  );
}
