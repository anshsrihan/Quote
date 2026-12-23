/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        terminal: {
          bg: '#070b12',
          panel: '#0c121e',
          elevated: '#111a2b',
          border: '#1e293b',
          'border-subtle': '#152033',
          text: '#e2e8f0',
          muted: '#8293ab',
          dim: '#55657d',
          accent: '#38bdf8',
          bid: '#10b981',
          ask: '#f43f5e',
          warn: '#f59e0b',
        },
      },
    },
  },
  plugins: [],
};
