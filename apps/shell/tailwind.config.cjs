/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#171714',
        panel: '#201f1b',
        line: '#38362f',
        amber: {
          300: '#f5d991',
          400: '#e9be59',
          500: '#c99732',
        },
      },
    },
  },
  plugins: [],
}
