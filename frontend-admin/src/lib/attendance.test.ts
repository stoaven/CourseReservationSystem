import { describe, expect, it } from "vitest";
import {
	ATTEND_ACTIONS,
	ATTEND_STAT_LABELS,
	type AttendanceRow,
	attendanceQuery,
	attendanceRangeSchema,
	cancelConfirmText,
	EMPTY_TEXT,
	rowActionText,
	STAT_KEYS,
} from "./attendance";

const row = (over: Partial<AttendanceRow>): AttendanceRow =>
	({
		id: 1,
		member_name: "王五",
		course_type: "自由训练",
		coach_name: "",
		boat_type: "2x",
		boat_label: "2x-03 · #2",
		status: "booked",
		status_text: "已预约",
		checker_name: "",
		created_at: null,
		allowed_actions: ["checkin", "absent", "cancel"],
		...over,
	}) as AttendanceRow;

describe("统计与操作映射", () => {
	it("五个统计按固定顺序给出标签", () => {
		expect(STAT_KEYS).toEqual(["attended", "absent", "adjusted", "booked", "cancelled"]);
		expect(ATTEND_STAT_LABELS.map((s) => s.label)).toEqual(["已签到", "缺勤", "教练调整", "未核销", "已取消"]);
	});

	it("三个操作按钮顺序固定", () => {
		expect(ATTEND_ACTIONS.map((a) => [a.action, a.label])).toEqual([
			["checkin", "签到"],
			["absent", "缺勤"],
			["cancel", "取消"],
		]);
	});
});

describe("文案", () => {
	it("取消确认点名字会员、日期与时段，并说明后果", () => {
		expect(cancelConfirmText({ memberName: "王五", date: "2026-12-19 周六", slot: "08:00 - 10:00" })).toBe(
			"将取消「王五」在 2026-12-19 周六 08:00 - 10:00 的预约：座位会释放，会员会收到取消通知。",
		);
	});

	it("成功提示", () => {
		expect(rowActionText("checkin", row({ member_name: "王五" }))).toBe("已为「王五」签到");
		expect(rowActionText("absent", row({ member_name: "王五" }))).toBe("已把「王五」标为缺勤");
		expect(rowActionText("cancel", row({ member_name: "王五" }))).toBe("已取消「王五」的预约");
	});

	it("空态", () => {
		expect(EMPTY_TEXT).toBe("所选范围没有预约记录");
	});
});

describe("查询", () => {
	it("范围校验复用公共的日期范围 schema", () => {
		expect(attendanceRangeSchema.safeParse({ start: "2026-12-19", end: "2026-12-21" }).success).toBe(true);
		expect(attendanceRangeSchema.safeParse({ start: "2026-12-22", end: "2026-12-21" }).success).toBe(false);
	});

	it("queryKey 带上起止日期", () => {
		expect(attendanceQuery("2026-12-19", "2026-12-21").queryKey).toEqual(["attendance", "2026-12-19", "2026-12-21"]);
	});
});
