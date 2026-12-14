/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" only in `npm run build:demo` (static GitHub Pages demo with an in-browser API). */
  readonly VITE_DEMO?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
