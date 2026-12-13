/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'
import { defineConfig } from 'vite'

/** Matches modules of these packages, with either path separator. */
const packages = (names: string) =>
  new RegExp(`node_modules[\\\\/](${names})[\\\\/]`)

// https://vite.dev/config/
export default defineConfig({
  devtools: {
    // Remove this `apply` property to enable devtools for build as well
    apply: 'serve',
  },
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: {
      output: {
        // A group also takes its modules' dependencies, so the groups the
        // whole app needs have priority over the one only the charts need.
        codeSplitting: {
          groups: [
            {
              name: 'react',
              test: packages('react|react-dom|react-router|scheduler'),
              priority: 30,
            },
            {
              name: 'query',
              test: packages('@tanstack[\\\\/](react-query|query-core)'),
              priority: 20,
            },
            {
              name: 'charts',
              test: packages('recharts|victory-vendor|d3-[a-z-]+|internmap'),
              priority: 10,
            },
          ],
        },
      },
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
})
