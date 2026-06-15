import {
  LayoutGrid, Receipt, Users as UsersIcon, CreditCard, Store, SlidersHorizontal,
  ShieldAlert, Database,
} from "lucide-react";
import HealthDot from "./HealthDot.jsx";
import GenerateButton from "./GenerateButton.jsx";

const ICONS = {
  dashboard:      LayoutGrid,
  transactions:   Receipt,
  fraudTrail:     ShieldAlert,
  schema:         Database,
  users:          UsersIcon,
  cards:          CreditCard,
  merchants:      Store,
  configurations: SlidersHorizontal,
};

export function Layout({ routes, active, onNavigate, children }) {
  return (
    <div className="min-h-screen flex">
      {/* Sidebar */}
      <aside className="w-60 shrink-0 border-r border-line bg-white">
        <div className="px-5 py-5 border-b border-line">
          <div className="flex items-center gap-2">
            <div className="h-7 w-7 rounded-lg bg-accent text-white grid place-items-center text-xs font-bold">
              FC
            </div>
            <div className="leading-tight">
              <p className="text-sm font-semibold text-ink">Fraud Console</p>
              <p className="text-[11px] text-ink-muted">Uzcard / Humo synthetic</p>
            </div>
          </div>
        </div>

        <nav className="p-3 space-y-0.5">
          {Object.entries(routes).map(([key, r]) => {
            const Icon = ICONS[key] || LayoutGrid;
            const isActive = active === key;
            return (
              <button
                key={key}
                onClick={() => onNavigate(key)}
                className={[
                  "group flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
                  isActive
                    ? "bg-accent-soft text-accent"
                    : "text-ink-muted hover:bg-surface-sunken hover:text-ink",
                ].join(" ")}
              >
                <Icon
                  size={16}
                  className={isActive ? "text-accent" : "text-ink-muted group-hover:text-ink"}
                />
                {r.label}
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Main column */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-line bg-white/80 backdrop-blur sticky top-0 z-10">
          <div className="h-full flex items-center justify-between px-6">
            <h1 className="text-sm font-semibold text-ink capitalize">
              {routes[active]?.label}
            </h1>
            <div className="flex items-center gap-3">
              <HealthDot />
              <GenerateButton />
            </div>
          </div>
        </header>

        <main className="flex-1 px-6 py-6 max-w-[1500px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
