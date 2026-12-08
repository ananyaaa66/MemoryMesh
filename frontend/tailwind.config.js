/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        mesh: {
          bg: "#0B0F1A",
          panel: "rgba(15, 22, 41, 0.72)",
          border: "rgba(148, 163, 184, 0.14)",
          accent: "#7C5CFF",
          current: "#10B981",
          historical: "#64748B",
          stale: "#F59E0B",
          disputed: "#F97316",
          rejected: "#F43F5E",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
