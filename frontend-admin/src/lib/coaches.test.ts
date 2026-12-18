import { describe, expect, it } from "vitest";
import {
	absentDayConfirmText,
	absentSlotConfirmText,
	type CoachesData,
	coachRangeSchema,
	coachStateOf,
	dayHeading,
	nextCoachState,
	privateCount,
	privateCountForDay,
	slotText,
} from "./coaches";

const data: CoachesData = {
	start: "2026-12-19",
	end: "2026-12-19",
	coaches: [
		{ id: 1, name: "王教练" },
		{ id: 2, name: "李教练" },
	],
	days: [
		{
			date: "2026-12-19",
			slots: [
				{ id: 10, start_text: "08:00", end_text: "10:00" },
				{ id: 11, start_text: "10:00", end_text: "12:00" },
			],
		},
	],
	states: { "1": { "11": "present_only" }, "2": { "10": "absent" } },
	private_counts: { "1": { "10": 2 } },
};

describe("nextCoachState", () => {
	it("可约 → 仅在场 → 不在场 → 可约", () => {
		expect(nextCoachState("available")).toBe("present_only");
		expect(nextCoachState("present_only")).toBe("absent");
		expect(nextCoachState("absent")).toBe("available");
	});

	it("未知状态当作可约", () => {
		expect(nextCoachState("whatever")).toBe("present_only");
	});
});

describe("矩阵取值", () => {
	it("没设置的格子是可约", () => {
		expect(coachStateOf(data, 1, 10)).toBe("available");
		expect(coachStateOf(data, 1, 11)).toBe("present_only");
		expect(coachStateOf(data, 99, 10)).toBe("available");
	});

	it("privateCount 只看已预约的私教，没有就是 0", () => {
		expect(privateCount(data, 1, 10)).toBe(2);
		expect(privateCount(data, 1, 11)).toBe(0);
		expect(privateCount(data, 2, 10)).toBe(0);
	});

	it("privateCountForDay 把当天各时段加总", () => {
		expect(privateCountForDay(data, 1, data.days[0])).toBe(2);
		expect(privateCountForDay(data, 2, data.days[0])).toBe(0);
	});
});

describe("确认文案", () => {
	it("单格不在场：点名教练、时段与节数", () => {
		expect(
			absentSlotConfirmText({ coachName: "王教练", date: "2026-12-19", slot: data.days[0].slots[0], count: 2 }),
		).toBe(
			"将把「王教练」在 2026-12-19 08:00 - 10:00 设为不在场：该时段已有 2 节被预约的私教课，会被取消并通知会员改约。",
		);
	});

	it("全天不在：点名教练、日期与节数", () => {
		expect(absentDayConfirmText({ coachName: "王教练", date: "2026-12-19", count: 2 })).toBe(
			"将把「王教练」在 2026-12-19 的全部时段设为不在场：当天已有 2 节被预约的私教课，会被取消并通知会员改约。",
		);
	});
});

describe("展示", () => {
	it("dayHeading 用 月日 周几", () => {
		expect(dayHeading("2026-12-19")).toBe("12月19日 周六");
	});

	it("slotText", () => {
		expect(slotText(data.days[0].slots[0])).toBe("08:00 - 10:00");
	});
});

describe("coachRangeSchema", () => {
	it("起止都填才合法", () => {
		expect(coachRangeSchema.safeParse({ start: "2026-12-19", end: "2026-12-21" }).success).toBe(true);
		const result = coachRangeSchema.safeParse({ start: "", end: "2026-12-21" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.path).toEqual(["start"]);
	});
});
