/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter", "ui-sans-serif", "system-ui", "-apple-system",
          "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif",
        ],
        mono: [
          "JetBrains Mono", "ui-monospace", "SFMono-Regular",
          "Menlo", "Consolas", "monospace",
        ],
      },
      colors: {
        ink:   { DEFAULT: "#0f172a", soft: "#1e293b", muted: "#475569" },
        line:  { DEFAULT: "#e5e7eb", strong: "#d1d5db" },
        surface: { DEFAULT: "#ffffff", soft: "#f8fafc", sunken: "#f1f5f9" },
        accent: { DEFAULT: "#4f46e5", soft: "#eef2ff", strong: "#4338ca" },
        good:  { DEFAULT: "#16a34a", soft: "#f0fdf4" },
        bad:   { DEFAULT: "#dc2626", soft: "#fef2f2" },
        warn:  { DEFAULT: "#d97706", soft: "#fffbeb" },
      },
      borderRadius: { xl: "0.875rem" },
      boxShadow: {
        soft: "0 1px 2px rgb(15 23 42 / 0.04), 0 1px 3px rgb(15 23 42 / 0.06)",
        ring: "0 0 0 4px rgb(79 70 229 / 0.12)",
      },
    },
  },
  plugins: [],
};
