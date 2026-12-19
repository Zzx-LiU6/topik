module.exports = {
  content: {
    relative: true,
    files: ['./index.html', './public/js/**/*.js'],
  },
  theme: {
    extend: {
      colors: {
        cream: {
          50: '#FFFEFA',
          100: '#FFF9F0',
          200: '#FFF5E6',
          300: '#F5EBE0',
          400: '#E8DDD4',
          500: '#D4C4B5',
          600: '#B8A89A',
          700: '#9A8A7A',
        },
        coffee: {
          300: '#C9B8A8',
          400: '#A89880',
          500: '#8B7355',
          600: '#6B5B45',
        },
      },
      fontFamily: {
        sans: ['Noto Sans KR', 'Noto Sans SC', 'sans-serif'],
      },
    },
  },
};
