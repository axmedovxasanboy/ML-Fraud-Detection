import { Search } from "lucide-react";

export function FiltersBar({ children, onApply, onReset }) {
  return (
    <div className="card p-3 mb-4 flex flex-wrap items-center gap-2">
      {children}
      <div className="flex-1" />
      {onReset && (
        <button className="btn-ghost" onClick={onReset}>Reset</button>
      )}
      {onApply && (
        <button className="btn-primary" onClick={onApply}>Apply</button>
      )}
    </div>
  );
}

export function Select({ value, onChange, children, placeholder, className = "" }) {
  return (
    <select
      className={`input !w-auto !py-1.5 ${className}`}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value)}
    >
      {placeholder && <option value="">{placeholder}</option>}
      {children}
    </select>
  );
}

export function TextInput({ value, onChange, placeholder, type = "text", className = "" }) {
  return (
    <input
      type={type}
      placeholder={placeholder}
      className={`input !w-auto !py-1.5 ${className}`}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

export function SearchInput({ value, onChange, placeholder, onSubmit }) {
  return (
    <div className="relative">
      <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-muted" />
      <input
        type="search"
        placeholder={placeholder}
        className="input !w-64 !pl-8 !py-1.5"
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && onSubmit) onSubmit(); }}
      />
    </div>
  );
}
