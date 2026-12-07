import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Builds the React islands into finos/static/dist (committed, so Flask needs no Node at runtime).
export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "../finos/static/dist",
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: { entry: "src/main.jsx", formats: ["iife"], name: "FinOSIslands", fileName: () => "islands.js" },
    rollupOptions: { output: { assetFileNames: "islands.[ext]" } }
  }
});
