import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, Info, X } from "lucide-react";

const ToastCtx = createContext(null);

let _id = 0;

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);

  const dismiss = useCallback((id) => {
    setItems((xs) => xs.filter((x) => x.id !== id));
  }, []);

  const push = useCallback(
    ({ kind = "info", title, description, ttl = 4500 }) => {
      const id = ++_id;
      setItems((xs) => [...xs, { id, kind, title, description }]);
      if (ttl) setTimeout(() => dismiss(id), ttl);
      return id;
    },
    [dismiss],
  );

  return (
    <ToastCtx.Provider value={{ push, dismiss }}>
      {children}
      <div className="fixed bottom-4 right-4 z-[60] flex w-80 flex-col gap-2">
        {items.map((t) => (
          <ToastItem key={t.id} t={t} onClose={() => dismiss(t.id)} />
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

function ToastItem({ t, onClose }) {
  const map = {
    success: { Icon: CheckCircle2, ring: "ring-good/30", color: "text-good" },
    error:   { Icon: AlertTriangle, ring: "ring-bad/30",  color: "text-bad" },
    info:    { Icon: Info, ring: "ring-accent/30", color: "text-accent" },
  };
  const { Icon, ring, color } = map[t.kind] || map.info;
  return (
    <div className={`card !shadow-soft p-3 flex gap-3 ring-1 ${ring}`}>
      <Icon size={18} className={`${color} mt-0.5 shrink-0`} />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium text-ink truncate">{t.title}</p>
        {t.description && (
          <p className="text-xs text-ink-muted mt-0.5 break-words">
            {t.description}
          </p>
        )}
      </div>
      <button className="text-ink-muted hover:text-ink shrink-0" onClick={onClose}>
        <X size={14} />
      </button>
    </div>
  );
}

export function useToast() {
  const ctx = useContext(ToastCtx);
  if (!ctx) throw new Error("useToast must be used inside ToastProvider");
  return ctx;
}
