import { describe, expect, it } from "vitest";
import { activeNavHref, NAV_ITEMS, navCrumbs } from "./nav";

describe("navigation items", () => {
	it("lists the seven entries in sidebar order", () => {
		expect(NAV_ITEMS.map((item) => item.title)).toEqual([
			"首页",
			"艇型与艇台账",
			"成员管理",
			"可预约时间范围",
			"教练与档期",
			"公告",
			"考勤报表",
		]);
	});

	it("hides exactly the three desktop-only entries on narrow screens", () => {
		expect(NAV_ITEMS.filter((item) => item.desktopOnly).map((item) => item.title)).toEqual([
			"可预约时间范围",
			"教练与档期",
			"考勤报表",
		]);
	});
});

describe("activeNavHref", () => {
	it.each([
		["/", "/"],
		["/boats", "/boats"],
		["/attendance", "/attendance"],
		["/announcements/8/edit", "/announcements"],
		["/nope", ""],
		["/boats-and-other", ""],
	])("maps %s to %j", (pathname, expected) => {
		expect(activeNavHref(pathname)).toBe(expected);
	});
});

describe("navCrumbs", () => {
	it("shows the page title for a top-level page", () => {
		expect(navCrumbs("/members")).toEqual([{ label: "成员管理" }]);
	});

	it("nests the announcement edit page under 公告", () => {
		expect(navCrumbs("/announcements/8/edit")).toEqual([
			{ label: "公告", href: "/announcements" },
			{ label: "编辑公告" },
		]);
	});

	it("falls back to the console name for unknown paths", () => {
		expect(navCrumbs("/nope")).toEqual([{ label: "管理后台" }]);
	});
});
