import { defineConfig } from "vite";

export default defineConfig({
  server: {
    port: 5173,
    strictPort: true,

    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        ws: true
      }
    }
  },

  preview: {
    port: 4173,
    strictPort: true
  },

  build: {
    outDir: "dist",
    emptyOutDir: true,

    assetsInlineLimit: 100000,

    rollupOptions: {
      output: {
        inlineDynamicImports: true
      }
    }
  }
});