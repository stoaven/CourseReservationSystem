import { describe, expect, it, vi } from "vitest";
import { FORBIDDEN_PATH, goToForbidden, loginRedirect, loginUrl, safeNext } from "./auth";

describe("safeNext", () => {
	it.each([
		"/admin/members",
		"/admin/attendance?start=2026-12-01&end=2026-12-07",
		"/admin/announcements/8/edit",
		"/admin",
	])("accepts %s", (next) => {
		expect(safeNext(next)).toBe(next);
	});

	it.each([
		undefined,
		"",
		"/",
		"/members",
		"https://evil.com/admin",
		"http://localhost:5173/admin/members",
		"//evil.com/admin",
		"/\\evil.com/admin",
		"/admin.evil.com",
		"/admin/login",
		"/admin/login?next=/admin/members",
		"/admin/forbidden",
		["/admin/members"],
	])("rejects %j back to the home page", (next) => {
		expect(safeNext(next)).toBe("/admin/");
	});
});

describe("loginUrl", () => {
	it("encodes the return address", () => {
		expect(loginUrl("/admin/attendance?start=2026-12-01&end=2026-12-07")).toBe(
			"/admin/login?next=%2Fadmin%2Fattendance%3Fstart%3D2026-12-01%26end%3D2026-12-07",
		);
	});

	it("omits next when returning to the home page", () => {
		expect(loginUrl("/admin/")).toBe("/admin/login");
	});
});

describe("loginRedirect", () => {
	it("targets the login page with the refused address as next", () => {
		const { options } = loginRedirect("/admin/attendance?start=2026-12-01&end=2026-12-07");
		expect(options).toMatchObject({
			to: "/login",
			replace: true,
			search: { next: "/admin/attendance?start=2026-12-01&end=2026-12-07" },
		});
	});
});

describe("forbidden", () => {
	it("is its own page outside the authed tree", () => {
		expect(FORBIDDEN_PATH).toBe("/admin/forbidden");
	});

	it("navigates there with replace so back does not return to the page that got the 403", () => {
		const replace = vi.fn();
		vi.stubGlobal("window", { location: { replace, pathname: "/admin/", search: "" } });
		goToForbidden();
		expect(replace).toHaveBeenCalledWith("/admin/forbidden");
		vi.unstubAllGlobals();
	});

	it("does nothing when already on the forbidden page", () => {
		const replace = vi.fn();
		vi.stubGlobal("window", { location: { replace, pathname: "/admin/forbidden", search: "" } });
		goToForbidden();
		expect(replace).not.toHaveBeenCalled();
		vi.unstubAllGlobals();
	});
});
