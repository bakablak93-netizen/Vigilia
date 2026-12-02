/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      screens: {
        // Short landscape screens (1366×768 projector, laptop in fullscreen): compact vertical spacing
        // so the demo screens fit without scrolling. Never applies at 1920×1080.
        short: { raw: "(min-width: 1024px) and (max-height: 860px)" },
      },
      colors: {
        lab: {
          bg: "#F7F9FB",
          surface: "#FFFFFF",
          primary: "#142B34",
          accent: "#087F70",
          text: "#17262E",
          muted: "#71818B",
          border: "#E4E9ED",
          danger: "#D95B5B",
          warning: "#D99A36",
          success: "#16886E",
        },
      },
      fontFamily: {
        // Onest — text; Unbounded — numbers, labels, buttons. Unbounded lacks the Kazakh letters
        // ә ғ қ ң ө ұ ү һ, so Onest follows it in every stack and supplies those glyphs.
        sans: ["Onest", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        display: ["Unbounded", "Onest", "system-ui", "sans-serif"],
        // Numbers were set in a monospace face; the redesign sets them in Unbounded (tabular-nums keeps columns aligned).
        mono: ["Unbounded", "Onest", "system-ui", "sans-serif"],
        label: ["Unbounded", "Onest", "system-ui", "sans-serif"],
      },
      fontSize: {
        // Captions are never smaller than 13 px.
        xs: ["13px", { lineHeight: "18px" }],
      },
    },
  },
  plugins: [],
};
