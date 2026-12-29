import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Espera a gravação terminar: sem isso, um arquivo salvo pela metade deixa a tela em
    // branco até a próxima mudança
    watch: { awaitWriteFinish: { stabilityThreshold: 100, pollInterval: 20 } },
    // Para o navegador, front e API ficam no mesmo endereço, como será na Vercel. O
    // cookie de sessão funciona sem CORS.
    proxy: { "/api": process.env.API_URL ?? "http://localhost:8000" },
  },
  // A política de segurança do site só aceita fontes vindas de arquivo, e não embutidas no CSS
  build: { assetsInlineLimit: 0 },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    restoreMocks: true,
  },
});
