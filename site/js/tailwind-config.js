/* Tailwind CSS Runtime Configuration */
window.tailwind = window.tailwind || {};
window.tailwind.config = {
  theme: {
    extend: {
      colors: {
        oled: "#000000",
        surface: "#070707",
        card: "#0a0a0a",
        amber: {
          DEFAULT: "#f59e0b",
          bright: "#fbbf24"
        },
        pink: {
          DEFAULT: "#ec4899",
          bright: "#f472b6"
        },
        turquoise: {
          DEFAULT: "#2dd4bf",
          bright: "#5eead4"
        },
        neongreen: {
          DEFAULT: "#39ff14",
          dim: "#22c55e"
        }
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"]
      }
    }
  }
};
