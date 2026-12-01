import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  optimizeDeps: {
    // Scan only the app entry. By default Vite also crawls public/pitch.html, a static page served
    // as-is that imports "three" through its own importmap (public/vendor/three), and logs
    // "three could not be resolved" on every start.
    entries: ["index.html"],
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8001",
        changeOrigin: true,
      },
    },
  },
});
