import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5173 },
  build: {
    // separate long-lived vendor chunks: app updates do not invalidate the cached libraries
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom"],
          motion: ["motion/react", "motion/react-m"],
          query: ["@tanstack/react-query"],
        },
      },
    },
  },
});
