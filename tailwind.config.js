/** @type {import('tailwindcss').Config} */
const palette = require('tailwindcss/colors');

function withTheme(name, shades) {
  return Object.fromEntries(shades.map((shade) => {
    const hex = palette[name][shade].slice(1);
    const channels = hex.match(/../g).map((channel) => Number.parseInt(channel, 16)).join(' ');
    return [shade, `rgb(var(--if-${name}-${shade}, ${channels}) / <alpha-value>)`];
  }));
}

module.exports = {
  content: [
    './templates/**/*.html',
    './app.py',
    './static/app.js'
  ],
  theme: {
    extend: {
      colors: {
        slate: withTheme('slate', [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]),
        emerald: withTheme('emerald', [200, 300, 400, 500, 600, 800, 950]),
        rose: withTheme('rose', [200, 300, 500, 800, 950]),
        amber: withTheme('amber', [100, 200, 300, 500]),
        violet: withTheme('violet', [300]),
      },
    },
  },
  plugins: []
};
