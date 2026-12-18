import { describe, expect, it } from "vitest";
import { STATUS_TONE_CLASS, type StatusTone, statusTone } from "./status";

describe("statusTone", () => {
	it("maps every booking status text to a tone", () => {
		const expected: Record<string, StatusTone> = {
			已签到: "ok",
			已预约: "todo",
			未核销: "todo",
			缺勤: "bad",
			已取消: "bad",
			教练调整: "mut",
		};
		for (const [text, tone] of Object.entries(expected)) {
			expect(statusTone(text)).toBe(tone);
			expect(STATUS_TONE_CLASS[tone]).not.toHaveLength(0);
		}
	});

	it("falls back to the neutral tone for unknown statuses", () => {
		expect(statusTone("随便什么")).toBe("mut");
	});
});
