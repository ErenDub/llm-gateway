import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

// A page reaches its own components as './_components/...', so the alias and any
// path that climbs out of a folder to reach `_components` point at another page.
const otherPageComponents = {
  regex: '^(@/pages/(.*/)?|(\\./)?(\\.\\./)+(.*/)?)_components(/|$)',
  message:
    "Import a page's own components as './_components/...'; move pieces shared between pages into src/ui",
}

const pagesFromUi = {
  regex: '^(@/|(\\./)?(\\.\\./)+)pages(/|$)',
  message: 'src/ui must not depend on pages; move the shared piece into src/ui',
}

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,
    },
  },
  {
    files: ['**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [otherPageComponents] }],
    },
  },
  {
    // Replaces the options above for these files, so it has to cover both cases.
    files: ['src/ui/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [pagesFromUi] }],
    },
  },
  {
    // shadcn/ui generated files export variant helpers next to components.
    files: ['src/ui/primitives/**/*.tsx'],
    rules: { 'react-refresh/only-export-components': 'off' },
  },
])
