import { z } from "zod";
import type { components } from "@/lib/api/schema";
import { requiredString } from "./forms";

export type BoatType = components["schemas"]["BoatTypeResponse"];
export type Boat = components["schemas"]["BoatResponse"];
export type UnavailableItem = components["schemas"]["UnavailableItem"];

export const BOAT_CODE_MAX = 32;
export const BOAT_NOTE_MAX = 64;
export const UNAVAILABLE_REASON_MAX = 64;

export const boatStatusText = (status: string) => ({ in_service: "可用", retired: "停用" })[status] ?? status;

export interface BoatGroup {
	typeCode: string;
	typeName: string | null;
	boats: Boat[];
}

function byCode(a: Boat, b: Boat) {
	return a.code < b.code ? -1 : a.code > b.code ? 1 : 0;
}

export function groupBoatsByType(boats: Boat[], types: BoatType[]): BoatGroup[] {
	const meta = new Map(types.map((t, i) => [t.id, { order: t.display_order ?? i, name: t.name }]));
	const groups = new Map<number, BoatGroup>();
	for (const b of [...boats].sort(byCode)) {
		const group = groups.get(b.boat_type_id) ?? {
			typeCode: b.boat_type_code ?? "—",
			typeName: meta.get(b.boat_type_id)?.name ?? null,
			boats: [],
		};
		group.boats.push(b);
		groups.set(b.boat_type_id, group);
	}
	const orderOf = (id: number) => meta.get(id)?.order ?? Number.MAX_SAFE_INTEGER;
	return [...groups.entries()]
		.sort(([a, ag], [b, bg]) => orderOf(a) - orderOf(b) || (ag.typeCode < bg.typeCode ? -1 : 1))
		.map(([, group]) => group);
}

export function unavailableBoatGroups(boats: Boat[], types: BoatType[]): BoatGroup[] {
	return groupBoatsByType(
		boats.filter((b) => b.status === "in_service"),
		types,
	);
}

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

export function unavailableDateText(date: string): string {
	const day = new Date(`${date}T00:00:00`);
	return Number.isNaN(day.getTime()) ? date : `${date} 周${WEEKDAYS[day.getDay()]}`;
}

export function localToday(now = new Date()): string {
	const pad = (n: number) => String(n).padStart(2, "0");
	return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function fieldErrorOf(error: z.ZodError, field: string): string | undefined {
	return error.issues.find((issue) => issue.path[0] === field)?.message;
}

export const boatFormSchema = z.object({
	code: requiredString("艇编号", BOAT_CODE_MAX),
	boat_type_id: z.string().min(1, "请选择艇型").transform(Number),
	note: z
		.string()
		.trim()
		.max(BOAT_NOTE_MAX, `备注最多 ${BOAT_NOTE_MAX} 个字符`)
		.transform((v) => v || null),
	status: z.enum(["in_service", "retired"]),
});

export function unavailableFormSchema(today: string) {
	return z.object({
		boat_id: z.string().min(1, "请选择艇").transform(Number),
		date: z
			.string()
			.min(1, "请选择日期")
			.refine((d) => d >= today, "只能登记今天及以后的日期"),
		reason: z
			.string()
			.trim()
			.max(UNAVAILABLE_REASON_MAX, `原因最多 ${UNAVAILABLE_REASON_MAX} 个字`)
			.transform((v) => v || null),
	});
}
