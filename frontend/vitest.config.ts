import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Component tests (R5) run in jsdom. The plain-node utility checks
// in tests/*.test.mjs keep running via their own npm scripts and
// are intentionally not picked up here.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true, // enables Testing Library auto-cleanup between tests
    include: ['tests/**/*.test.tsx'],
  },
})
