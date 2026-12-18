import { describe, expect, it } from "vitest";
import {
	boatFormSchema,
	boatStatusText,
	fieldErrorOf,
	groupBoatsByType,
	localToday,
	unavailableBoatGroups,
	unavailableFormSchema,
} from "./boats";
import { dateWithWeekday } from "./utils";

const type = (id: number, code: string, display_order: number) => ({
	id,
	code,
	name: `${code} 单人艇`,
	seat_count: 1,
	oar_count: 2,
	capacity: 0,
	display_order,
});

const boat = (id: number, code: string, boat_type_id: number, boat_type_code: string, status = "in_service") => ({
	id,
	code,
	boat_type_id,
	boat_type_code,
	status,
	note: null,
});

describe("boatStatusText", () => {
	it("maps backend status codes to the texts the console shows", () => {
		expect(boatStatusText("in_service")).toBe("可用");
		expect(boatStatusText("retired")).toBe("停用");
		expect(boatStatusText("something_else")).toBe("something_else");
	});
});

describe("groupBoatsByType", () => {
	const types = [type(2, "2x", 20), type(1, "1x", 10)];
	const boats = [boat(3, "2x-02", 2, "2x", "retired"), boat(1, "1x-02", 1, "1x"), boat(2, "1x-01", 1, "1x")];

	it("groups boats by type in display order and sorts boats by code", () => {
		const groups = groupBoatsByType(boats, types);
		expect(groups.map((g) => g.typeCode)).toEqual(["1x", "2x"]);
		expect(groups[0].boats.map((b) => b.code)).toEqual(["1x-01", "1x-02"]);
		expect(groups[1].boats.map((b) => b.code)).toEqual(["2x-02"]);
	});

	it("leaves out types without boats", () => {
		expect(groupBoatsByType([], types)).toEqual([]);
	});
});

describe("unavailableBoatGroups", () => {
	it("only offers in-service boats, since retired ones cannot be registered", () => {
		const groups = unavailableBoatGroups(
			[boat(1, "1x-01", 1, "1x"), boat(2, "1x-02", 1, "1x", "retired")],
			[type(1, "1x", 10)],
		);
		expect(groups).toHaveLength(1);
		expect(groups[0].boats.map((b) => b.code)).toEqual(["1x-01"]);
	});
});

describe("dateWithWeekday", () => {
	it("appends the weekday to an ISO date", () => {
		expect(dateWithWeekday("2026-12-19")).toBe("2026-12-19 周六");
	});
});

describe("localToday", () => {
	it("formats the local date as YYYY-MM-DD", () => {
		expect(localToday(new Date(2026, 11, 19, 0, 5))).toBe("2026-12-19");
		expect(localToday(new Date(2026, 0, 3, 23, 55))).toBe("2026-01-03");
	});
});

describe("boatFormSchema", () => {
	const valid = { code: "1x-06", boat_type_id: "1", note: "  新艇 ", status: "in_service" };

	it("turns the form values into the API body", () => {
		expect(boatFormSchema.parse(valid)).toEqual({ code: "1x-06", boat_type_id: 1, note: "新艇", status: "in_service" });
		expect(boatFormSchema.parse({ ...valid, note: "" }).note).toBeNull();
	});

	it("requires a boat type and a code", () => {
		const noType = boatFormSchema.safeParse({ ...valid, boat_type_id: "" });
		expect(noType.success).toBe(false);
		if (!noType.success) expect(fieldErrorOf(noType.error, "boat_type_id")).toBe("请选择艇型");
		const noCode = boatFormSchema.safeParse({ ...valid, code: "  " });
		expect(noCode.success).toBe(false);
		if (!noCode.success) expect(fieldErrorOf(noCode.error, "code")).toBe("请输入艇编号");
	});
});

describe("unavailableFormSchema", () => {
	const today = "2026-12-19";
	const valid = { boat_id: "7", date: "2026-12-20", reason: " 维修 " };

	it("turns the form values into the API body", () => {
		expect(unavailableFormSchema(today).parse(valid)).toEqual({ boat_id: 7, date: "2026-12-20", reason: "维修" });
		expect(unavailableFormSchema(today).parse({ ...valid, reason: "" }).reason).toBeNull();
		expect(unavailableFormSchema(today).parse({ ...valid, date: today }).date).toBe(today);
	});

	it("rejects a past date, a missing boat and a long reason", () => {
		const schema = unavailableFormSchema(today);
		const past = schema.safeParse({ ...valid, date: "2026-12-18" });
		expect(past.success).toBe(false);
		if (!past.success) expect(fieldErrorOf(past.error, "date")).toBe("只能登记今天及以后的日期");
		const noBoat = schema.safeParse({ ...valid, boat_id: "" });
		expect(noBoat.success).toBe(false);
		if (!noBoat.success) expect(fieldErrorOf(noBoat.error, "boat_id")).toBe("请选择艇");
		const long = schema.safeParse({ ...valid, reason: "长".repeat(65) });
		expect(long.success).toBe(false);
		if (!long.success) expect(fieldErrorOf(long.error, "reason")).toBe("原因最多 64 个字");
	});
});
