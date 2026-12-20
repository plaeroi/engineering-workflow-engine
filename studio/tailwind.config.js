/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          950: "#0b0d10",
          900: "#12151a",
          850: "#181c22",
          800: "#1e232b",
          700: "#2a313c",
        },
        accent: {
          500: "#38bdf8",
          600: "#0284c7",
        },
      },
      fontFamily: {
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
