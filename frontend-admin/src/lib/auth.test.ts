import { describe, expect, it } from "vitest";
import { loginRedirect, loginUrl, safeNext } from "./auth";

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
