import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#101419",
        sidebar: "#0c1015",
        panel: "#151b22",
        edge: "#29323d",
        ink: "#edf2f7",
        muted: "#a3afbf",
        accent: "#67d9c0",
        danger: "#ff9b9b",
      },
    },
  },
} satisfies Config;
