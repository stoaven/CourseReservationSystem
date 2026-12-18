import { describe, expect, it } from "vitest";
import { homeEmptyText, visibleGroups } from "./dashboard";

const group = (id: number, active: number, cancelled = 0) => ({
	slot: { id },
	active_count: active,
	cancelled_count: cancelled,
	rows: [],
});

describe("visibleGroups", () => {
	it("hides slots whose bookings are all cancelled by default", () => {
		const groups = [group(1, 3), group(2, 0, 3), group(3, 1, 2)];
		expect(visibleGroups(groups, false).map((g) => g.slot.id)).toEqual([1, 3]);
	});

	it("shows every slot once the toggle is on", () => {
		const groups = [group(1, 3), group(2, 0, 3)];
		expect(visibleGroups(groups, true).map((g) => g.slot.id)).toEqual([1, 2]);
	});
});

describe("homeEmptyText", () => {
	it("says there are no courses when the day has no slots", () => {
		expect(homeEmptyText({ slotCount: 0, groupCount: 0, visibleCount: 0 })).toBe("今日暂无课次");
	});

	it("says nobody booked when slots exist without bookings", () => {
		expect(homeEmptyText({ slotCount: 2, groupCount: 0, visibleCount: 0 })).toBe("今日暂无约课");
	});

	it("explains why nothing shows when every slot is hidden as all-cancelled", () => {
		expect(homeEmptyText({ slotCount: 2, groupCount: 2, visibleCount: 0 })).toBe("今日的预约都已取消");
	});

	it("says nothing when there is something to show", () => {
		expect(homeEmptyText({ slotCount: 2, groupCount: 1, visibleCount: 1 })).toBeUndefined();
	});
});
