import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";

createRoot(document.getElementById("root")!).render(
	<StrictMode>
		<main className="p-6">
			<h1 className="text-2xl font-semibold">赛艇俱乐部 管理后台</h1>
			<p className="text-muted-foreground">脚手架占位页</p>
		</main>
	</StrictMode>,
);
