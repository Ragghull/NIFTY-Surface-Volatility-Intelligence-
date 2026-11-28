/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        warm: {
          bg: '#FAF9F5',
          panel: '#FFFFFF',
          panelMuted: '#F0EEE6',
          border: '#E8E6DC',
          text: '#141413',
          muted: '#5E5D59',
          terracotta: '#D97757',
          terracottaDark: '#C15F40',
          terracottaLight: '#FBECE7',
        },
        dark: {
          950: '#FAF9F5',
          900: '#FFFFFF',
          850: '#F0EEE6',
          800: '#E8E6DC',
          700: '#D1D0C7',
          600: '#8E8D8A',
        },
        terminal: {
          cyan: '#D97757',
          emerald: '#141413',
          amber: '#5E5D59',
          rose: '#D97757',
          blue: '#141413',
          purple: '#5E5D59',
        }
      },
      fontFamily: {
        serif: ['Georgia', 'Cambria', '"Times New Roman"', 'Times', 'serif'],
        sans: ['-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', 'Helvetica', 'Arial', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      borderRadius: {
        DEFAULT: '8px',
        lg: '10px',
        xl: '12px',
      }
    },
  },
  plugins: [],
};
