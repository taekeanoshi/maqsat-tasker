/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)", fg: "var(--fg)", hint: "var(--hint)", surface: "var(--surface)",
        accent: "var(--accent)", "accent-fg": "var(--accent-fg)", line: "var(--line)",
        danger: "var(--danger)", warn: "var(--warn)", ok: "var(--ok)",
      },
      fontFamily: {
        sans: ["-apple-system", "BlinkMacSystemFont", "Roboto", "Segoe UI", "Helvetica Neue", "Arial", "sans-serif"],
      },
    },
  },
  plugins: [],
};
