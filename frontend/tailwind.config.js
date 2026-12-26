/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      colors: {
        swiggy: {
          DEFAULT: '#FC8019',
          hover: '#E06D0D',
          soft: '#FFF4EA',
          border: '#FFD8B5',
        },
        zomato: {
          DEFAULT: '#E23744',
          hover: '#C82333',
          soft: '#FEF2F2',
        },
        veg: {
          DEFAULT: '#1B8E3E',
          hover: '#167433',
          soft: '#EDF8F0',
        },
        brand: {
          50: '#FFF4EA',
          100: '#FFE4CC',
          500: '#FC8019',
          600: '#FC8019',
          700: '#E06D0D',
        },
        charcoal: {
          DEFAULT: '#1C1C1C',
          muted: '#686B78',
          subtle: '#93959F',
        },
      },
    },
  },
  plugins: [],
};
