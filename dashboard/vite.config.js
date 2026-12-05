import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Proxy /api to the Flask server started by `blackbox serve`.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:5000",
    },
  },
});
