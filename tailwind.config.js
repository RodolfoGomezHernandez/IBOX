/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './templates/**/*.html',
    './**/templates/**/*.html',
    './**/forms.py', 
  ],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: '#3454d1',
          50: '#f0f3ff',
          100: '#ebeefa',
          200: '#dae0f7',
          300: '#b4c1f0',
          400: '#879ee6',
          500: '#5f7edb',
          600: '#3454d1',
          700: '#2a44a8',
          800: '#223685',
          900: '#1b2a66',
          soft: '#ebeefa',
          border: '#dae0f7',
        },
        secondary: {
          DEFAULT: '#64748b',
          soft: '#eff0f6',
        },
        success: {
          DEFAULT: '#17c666',
          soft: '#e1fbed',
          border: '#b3f6d1',
        },
        warning: {
          DEFAULT: '#ffa21d',
          soft: '#ffebd0',
          border: '#ffddac',
        },
        danger: {
          DEFAULT: '#ea4d4d',
          soft: '#fdeded',
          border: '#fbdfdf',
        },
        info: {
          DEFAULT: '#3dc7be',
          soft: '#dbf5f3',
          border: '#c4eeeb',
        },
        duralux: {
          dark: '#283c50',
          darken: '#001327',
          body: '#f0f2f8',
          text: '#4b5563',
          border: '#e5e7eb',
        },
        bops: {
          500: '#3454d1',
          600: '#2a44a8',
          light: '#6080f5',
          navy: '#0f172a',
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      borderRadius: {
        DEFAULT: '6px',
        card: '6px',
        nav: '5px',
      }
    },
  },
  plugins: [],
}
