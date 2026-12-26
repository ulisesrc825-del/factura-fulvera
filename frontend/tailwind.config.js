/** Tokens de diseño Fulvera (documento §6). */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: { 50: "#F5F3FF", 100: "#EDE9FE", 200: "#DDD6FE", 500: "#8B5CF6", 600: "#7C3AED", 700: "#6D28D9", 800: "#5B21B6", 900: "#4C1D95" },
        primary: { 50: "#ECFEFF", 100: "#CFFAFE", 400: "#22D3EE", 500: "#06B6D4", 600: "#0891B2", 700: "#0E7490" },
        success: { 50: "#ECFDF5", 100: "#D1FAE5", 500: "#10B981", 700: "#047857" },
        warning: { 50: "#FFFBEB", 100: "#FEF3C7", 500: "#F59E0B", 700: "#B45309" },
        danger: { 50: "#FFF1F2", 100: "#FFE4E6", 500: "#F43F5E", 700: "#BE123C" },
        surface: "#F8FAFC",
      },
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "Segoe UI", "Roboto", "sans-serif"] },
      boxShadow: {
        card: "0 1px 2px rgba(15,23,42,.04), 0 1px 3px rgba(15,23,42,.06)",
        pop: "0 10px 30px -10px rgba(76,29,149,.25)",
      },
      keyframes: { "fade-in": { from: { opacity: 0, transform: "translateY(4px)" }, to: { opacity: 1, transform: "none" } } },
      animation: { "fade-in": "fade-in .2s ease-out" },
    },
  },
  plugins: [],
};
