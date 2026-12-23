import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import devEngine from "./dev-engine.mjs";

export default defineConfig({
  plugins: [react(), devEngine()],
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
    host: "127.0.0.1",
    cors: false,
    watch: { ignored: ["**/src-tauri/**"] },
  },
});
