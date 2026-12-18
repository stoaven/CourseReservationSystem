import { createMemoryHistory } from "@tanstack/react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { queryClient } from "./query-client";
import { getRouter } from "./router";

afterEach(() => {
	vi.unstubAllGlobals();
	queryClient.clear();
});

function stubMeResponse(data: unknown, status = 200) {
	vi.stubGlobal(
		"fetch",
		vi.fn(async () =>
			Response.json({ code: status === 200 ? 0 : status, message: status === 200 ? "ok" : "未登录", data }, { status }),
		),
	);
}

async function load(path: string) {
	const router = getRouter({ history: createMemoryHistory({ initialEntries: [path] }) });
	await router.load();
	return router;
}

function routeIds(router: Awaited<ReturnType<typeof load>>) {
	return router.state.matches.map((m) => m.routeId);
}

describe("admin routes", () => {
	it("serves the home page at /admin/", async () => {
		const router = await load("/admin/");
		expect(routeIds(router)).toEqual(["__root__", "/_authed", "/_authed/"]);
	});

	it.each(["boats", "members", "hours", "coaches", "announcements", "attendance"])(
		"resolves /admin/%s on direct access",
		async (page) => {
			const router = await load(`/admin/${page}`);
			expect(routeIds(router)).toEqual(["__root__", "/_authed", `/_authed/${page}`]);
		},
	);

	it("keeps the date range query on /admin/attendance", async () => {
		const router = await load("/admin/attendance?start=2026-12-01&end=2026-12-07");
		expect(router.state.location.search).toEqual({ start: "2026-12-01", end: "2026-12-07" });
		expect(routeIds(router)).toEqual(["__root__", "/_authed", "/_authed/attendance"]);
	});

	it("parses the announcement id on the edit page", async () => {
		const router = await load("/admin/announcements/8/edit");
		expect(routeIds(router)).toEqual(["__root__", "/_authed", "/_authed/announcements_/$id/edit"]);
		expect(router.state.matches.at(-1)?.params).toEqual({ id: "8" });
	});

	it("serves the login page outside the authed layout", async () => {
		const router = await load("/admin/login?next=%2Fadmin%2Fmembers");
		expect(routeIds(router)).toEqual(["__root__", "/login"]);
		expect(router.state.location.search).toEqual({ next: "/admin/members" });
	});

	it("serves the forbidden page outside the authed layout without asking /me", async () => {
		stubMeResponse(null, 401);
		const router = await load("/admin/forbidden");
		expect(routeIds(router)).toEqual(["__root__", "/forbidden"]);
	});

	it("does not mount the login page for signed-in staff", async () => {
		stubMeResponse({ id: 1, name: "教练甲" });
		const router = await load("/admin/login?next=%2Fadmin%2Fmembers");
		expect(routeIds(router)).toEqual([]);
	});

	it("keeps signed-out staff on the login page", async () => {
		stubMeResponse(null, 401);
		const router = await load("/admin/login?next=%2Fadmin%2Fmembers");
		expect(routeIds(router)).toEqual(["__root__", "/login"]);
	});

	it("reports not found for unknown paths under /admin", async () => {
		const router = await load("/admin/nope");
		expect(router.state.location.pathname).toBe("/nope");
		expect(router.state.matches[0]?._notFound).toBe(true);
	});

	it("provides the query client to every route", async () => {
		const router = await load("/admin/boats");
		const queryClient = router.options.context.queryClient;
		expect(router.state.matches[0].context).toMatchObject({ queryClient });
	});
});
