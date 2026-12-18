import { describe, expect, it } from "vitest";
import { dateWithWeekday } from "./utils";

describe("dateWithWeekday", () => {
	it("在日期后标出星期几", () => {
		expect(dateWithWeekday("2026-12-19")).toBe("2026-12-19 周六");
	});

	it("无法解析时原样返回", () => {
		expect(dateWithWeekday("not-a-date")).toBe("not-a-date");
	});
});
