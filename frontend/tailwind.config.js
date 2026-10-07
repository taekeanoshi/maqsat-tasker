/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)", fg: "var(--fg)", hint: "var(--hint)", surface: "var(--surface)",
        accent: "var(--accent)", "accent-fg": "var(--accent-fg)", line: "var(--line)",
        danger: "var(--danger)", warn: "var(--warn)", ok: "var(--ok)", faint: "var(--faint)", hover: "var(--hover)",
      },
      fontFamily: {
        sans: ["ui-sans-serif", "-apple-system", "BlinkMacSystemFont", "Segoe UI Variable Display", "Segoe UI",
          "Helvetica", "Roboto", "Arial", "sans-serif", "Apple Color Emoji", "Segoe UI Emoji"],
      },
      boxShadow: { pop: "var(--shadow)" },
    },
  },
  plugins: [],
};
