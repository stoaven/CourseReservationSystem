// Export the backend's OpenAPI document with its .venv, keep only /api/admin/* paths,
// and turn them into src/lib/api/schema.d.ts with openapi-typescript.
// openapi-typescript drives the TypeScript 5 compiler API, which the TypeScript 7 in this
// project no longer ships, so it runs through pnpm dlx in its own cached environment.
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OPENAPI_TYPESCRIPT = "7.13.0";
const root = fileURLToPath(new URL("..", import.meta.url));
const backend = path.resolve(root, "..", "backend");
const python = path.join(backend, ".venv", "bin", "python");

const raw = execFileSync(python, ["-c", "import json; from app.main import app; print(json.dumps(app.openapi()))"], {
	cwd: backend,
	encoding: "utf8",
});
const spec = JSON.parse(raw);
const paths = Object.fromEntries(Object.entries(spec.paths).filter(([p]) => p.startsWith("/api/admin/")));
const components = spec.components ?? {};
const securitySchemes = components.securitySchemes ?? {};
const schemas = components.schemas ?? {};

// Every 200 response is typed as the ApiOk envelope, but the client unwraps it before
// callers see the data, so the generated type for a 200 response is the envelope's data.
for (const item of Object.values(paths)) {
	for (const operation of Object.values(item)) {
		const schema = operation?.responses?.["200"]?.content?.["application/json"]?.schema;
		const match = typeof schema?.$ref === "string" && schema.$ref.match(/^#\/components\/schemas\/(ApiOk_.+)$/);
		if (match)
			operation.responses["200"].content["application/json"].schema = schemas[match[1]]?.properties?.data ?? {};
	}
}
for (const name of Object.keys(schemas)) {
	if (name.startsWith("ApiOk_")) delete schemas[name];
}

const dir = mkdtempSync(path.join(tmpdir(), "rowing-openapi-"));
const jsonPath = path.join(dir, "openapi.json");
try {
	writeFileSync(
		jsonPath,
		JSON.stringify({
			openapi: spec.openapi,
			info: { title: "赛艇俱乐部 管理后台接口", version: spec.info?.version ?? "0" },
			components: { schemas: components.schemas ?? {}, securitySchemes },
			paths,
		}),
	);
	execFileSync(
		"pnpm",
		["dlx", `openapi-typescript@${OPENAPI_TYPESCRIPT}`, jsonPath, "-o", path.join(root, "src/lib/api/schema.d.ts")],
		{ cwd: root, stdio: "inherit" },
	);
	console.log(`generated src/lib/api/schema.d.ts from ${Object.keys(paths).length} admin paths`);
} finally {
	rmSync(dir, { recursive: true, force: true });
}
