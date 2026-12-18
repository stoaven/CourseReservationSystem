import { describe, expect, it } from "vitest";
import type { components } from "@/lib/api/schema";
import {
	deleteExceptionText,
	deleteSlotText,
	deleteWindowText,
	exceptionFormSchema,
	exceptionTimeText,
	generatedText,
	generateFormSchema,
	slotText,
	toExceptionBody,
	toWindowBody,
	weekdaysWithWindows,
	windowDurationMinutes,
	windowFormSchema,
	windowText,
} from "./hours";

type WeekdayGroup = components["schemas"]["WeekdayGroup"];
type WindowView = components["schemas"]["WindowView"];
type ExceptionView = components["schemas"]["ExceptionView"];

function window(over: Partial<WindowView> = {}): WindowView {
	return { id: 1, start_time: "08:00", end_time: "12:00", enabled: true, ...over };
}

function group(weekday: number, windows: WindowView[], enabled = true): WeekdayGroup {
	return { weekday, weekday_text: ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][weekday], windows, enabled };
}

function exception(over: Partial<ExceptionView> = {}): ExceptionView {
	return {
		id: 1,
		date: "2026-12-25",
		mode: "closed",
		mode_text: "关闭当日",
		start_time: null,
		end_time: null,
		...over,
	};
}

const weekly = { weekday: 1, start_time: "08:00", end_time: "12:00" };
const dated = { weekday: 1, start_time: "07:00", end_time: "11:00", valid_from: "2026-12-21", valid_to: "2026-12-31" };

describe("windowDurationMinutes", () => {
	it("普通窗口按分钟差", () => {
		expect(windowDurationMinutes("08:00", "12:00")).toBe(240);
	});

	it("结束早于开始视为跨到次日", () => {
		expect(windowDurationMinutes("23:00", "01:00")).toBe(120);
	});
});

describe("windowFormSchema", () => {
	it("长期窗口不需要生效日期", () => {
		expect(windowFormSchema.safeParse(weekly).success).toBe(true);
	});

	it("时长不是 2 小时整数倍时报错", () => {
		const result = windowFormSchema.safeParse({ ...weekly, end_time: "13:00" });
		expect(result.success).toBe(false);
		if (!result.success) {
			expect(result.error.issues[0]?.message).toBe("窗口时长必须为 2 小时的整数倍");
			expect(result.error.issues[0]?.path).toEqual(["end_time"]);
		}
	});

	it("结束早于开始但跨日满 2 小时也算合法", () => {
		expect(windowFormSchema.safeParse({ ...weekly, start_time: "23:00", end_time: "01:00" }).success).toBe(true);
	});

	it("临时窗口生效起止只填一个报错", () => {
		const result = windowFormSchema.safeParse({ ...dated, valid_to: "" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.message).toBe("临时窗口须同时填写生效起止日期");
	});

	it("临时窗口生效止早于生效起报错", () => {
		const result = windowFormSchema.safeParse({ ...dated, valid_to: "2026-12-01" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.message).toBe("生效结束日期不能早于开始日期");
	});

	it("生效起止相等是合法的闭区间", () => {
		expect(windowFormSchema.safeParse({ ...dated, valid_to: "2026-12-21" }).success).toBe(true);
	});

	it("星期越界报错", () => {
		expect(windowFormSchema.safeParse({ ...weekly, weekday: 7 }).success).toBe(false);
	});
});

describe("toWindowBody", () => {
	it("长期窗口不带生效日期", () => {
		const parsed = windowFormSchema.parse({ ...weekly, valid_from: "", valid_to: "" });
		expect(toWindowBody(parsed)).toEqual({
			weekday: 1,
			start_time: "08:00",
			end_time: "12:00",
			enabled: true,
			valid_from: null,
			valid_to: null,
		});
	});

	it("临时窗口带上生效日期", () => {
		expect(toWindowBody(windowFormSchema.parse(dated))).toMatchObject({
			valid_from: "2026-12-21",
			valid_to: "2026-12-31",
		});
	});
});

describe("exceptionFormSchema", () => {
	it("关闭当日不需要起止时间", () => {
		expect(
			exceptionFormSchema.safeParse({ date: "2026-12-25", mode: "closed", start_time: "", end_time: "" }).success,
		).toBe(true);
	});

	it("加开时段缺起止时间报错", () => {
		const result = exceptionFormSchema.safeParse({
			date: "2026-12-25",
			mode: "extra",
			start_time: "07:00",
			end_time: "",
		});
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.message).toBe("加开时段必须指定起止时间");
	});

	it("加开时段时长同样要满 2 小时整数倍", () => {
		const result = exceptionFormSchema.safeParse({
			date: "2026-12-25",
			mode: "extra",
			start_time: "07:00",
			end_time: "08:30",
		});
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.message).toBe("窗口时长必须为 2 小时的整数倍");
	});

	it("日期为空报错", () => {
		const result = exceptionFormSchema.safeParse({ date: "", mode: "closed", start_time: "", end_time: "" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.path).toEqual(["date"]);
	});

	it("toExceptionBody：关闭当日时起止为 null", () => {
		expect(
			toExceptionBody(
				exceptionFormSchema.parse({ date: "2026-12-25", mode: "closed", start_time: "07:00", end_time: "09:00" }),
			),
		).toEqual({
			date: "2026-12-25",
			mode: "closed",
			start_time: null,
			end_time: null,
		});
	});
});

describe("generateFormSchema", () => {
	it("默认 7 天合法", () => {
		expect(generateFormSchema.safeParse({ days: "7" }).success).toBe(true);
	});

	it.each(["0", "61", "abc", ""])("%j 不是 1–60 的整数", (days) => {
		const result = generateFormSchema.safeParse({ days });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.message).toBe("天数须为 1 到 60 的整数");
	});
});

describe("删除确认文案", () => {
	it("窗口：点名对象并说明已生成的时间片不清理", () => {
		expect(deleteWindowText({ weekday_text: "周一", start_time: "08:00", end_time: "12:00" })).toBe(
			"将删除 周一 08:00 - 12:00 的窗口，删除后不可恢复。已生成的时间片不会自动清理，需要在下方的时段列表里逐个删除。",
		);
	});

	it("例外：按类型说明", () => {
		expect(deleteExceptionText(exception())).toBe(
			"将删除 2026-12-25 的例外（关闭当日），删除后不可恢复。已生成的时间片不会自动清理。",
		);
		expect(
			deleteExceptionText(exception({ mode: "extra", mode_text: "加开时段", start_time: "07:00", end_time: "09:00" })),
		).toBe("将删除 2026-12-25 的例外（加开时段 07:00 - 09:00），删除后不可恢复。已生成的时间片不会自动清理。");
	});

	it("时间片：说明连同艇额度与教练档期", () => {
		expect(deleteSlotText("2026-12-24", { start_text: "20:00", end_text: "22:00" })).toBe(
			"将删除 2026-12-24 20:00 - 22:00 的时间片，删除后不可恢复；该时段的艇额度与教练档期一并清除。",
		);
	});
});

describe("展示文字", () => {
	it("windowText", () => {
		expect(windowText(window())).toBe("08:00 - 12:00");
	});

	it("exceptionTimeText：关闭当日显示 —，加开显示时段", () => {
		expect(exceptionTimeText(exception())).toBe("—");
		expect(exceptionTimeText(exception({ mode: "extra", start_time: "07:00", end_time: "09:00" }))).toBe(
			"07:00 - 09:00",
		);
	});

	it("slotText", () => {
		expect(slotText({ start_text: "08:00", end_text: "10:00" })).toBe("08:00 - 10:00");
	});

	it("generatedText", () => {
		expect(generatedText(12)).toBe("本次生成 12 个时间片");
	});

	it("weekdaysWithWindows 只保留有窗口的星期", () => {
		const rows = weekdaysWithWindows([group(0, [window()]), group(1, []), group(5, [window({ id: 2 })], false)]);
		expect(rows.map((g) => g.weekday_text)).toEqual(["周一", "周六"]);
		expect(rows[1]?.enabled).toBe(false);
	});
});
