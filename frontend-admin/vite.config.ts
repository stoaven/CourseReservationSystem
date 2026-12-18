import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import viteReact from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
	base: "/admin/",
	plugins: [tanstackRouter({ target: "react", autoCodeSplitting: true }), tailwindcss(), viteReact()],
	resolve: {
		alias: {
			"@": fileURLToPath(new URL("./src", import.meta.url)),
		},
	},
	server: {
		// 同源代理，HttpOnly Cookie 直接可用；后端校验 Origin 与 Host 同源，需改写成后端自己的地址
		proxy: {
			"/api": {
				target: "http://127.0.0.1:8123",
				changeOrigin: true,
				headers: { origin: "http://127.0.0.1:8123" },
			},
			"/media": "http://127.0.0.1:8123",
		},
	},
});
