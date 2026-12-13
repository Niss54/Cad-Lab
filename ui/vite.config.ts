import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173 },
  build: {
    // three.js + drei is ~1 MB on its own; it's one cacheable chunk served over the LAN
    chunkSizeWarningLimit: 1100,
    rollupOptions: {
      output: {
        // three.js is most of the bundle; keep it in its own cacheable chunk
        manualChunks: (id) => (id.includes('node_modules/three') || id.includes('@react-three') ? 'three' : undefined),
      },
    },
  },
})
