import { z } from "zod";
import type { paths } from "@/lib/api/schema";

export type CoachesData = NonNullable<
	paths["/api/admin/coaches"]["get"]["responses"][200]["content"]["application/json"]
>;

export type CoachState = "available" | "present_only" | "absent";

export const COACH_STATE_LABEL: Record<CoachState, string> = {
	available: "可约",
	present_only: "仅在场",
	absent: "不在场",
};

export const COACHES_INTRO =
	"点击格子循环切换：可约 → 仅在场 → 不在场。「仅在场」表示教练在场但不能约私教课；「不在场」会让该时段的私教预约被取消并通知会员改约。";

export const EMPTY_RANGE_TEXT = "所选范围没有可约时段";

const WEEKDAY_CHARS = ["日", "一", "二", "三", "四", "五", "六"];

export const coachRangeSchema = z
	.object({
		start: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "请填写开始日期"),
		end: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "请填写结束日期"),
	})
	.superRefine((range, ctx) => {
		if (range.end < range.start) {
			ctx.addIssue({ code: "custom", path: ["end"], message: "结束日期不能早于开始日期" });
		}
	});

export function nextCoachState(state: string): CoachState {
	if (state === "present_only") return "absent";
	if (state === "absent") return "available";
	return "present_only";
}

export function coachStateOf(data: CoachesData, coachId: number, slotId: number): CoachState {
	const state = data.states[String(coachId)]?.[String(slotId)];
	return state === "present_only" || state === "absent" ? state : "available";
}

export function privateCount(data: CoachesData, coachId: number, slotId: number): number {
	return data.private_counts?.[String(coachId)]?.[String(slotId)] ?? 0;
}

export function privateCountForDay(data: CoachesData, coachId: number, day: CoachesData["days"][number]): number {
	return day.slots.reduce((sum, slot) => sum + privateCount(data, coachId, slot.id), 0);
}

export function absentSlotConfirmText({
	coachName,
	date,
	slot,
	count,
}: {
	coachName: string;
	date: string;
	slot: { start_text: string; end_text: string };
	count: number;
}): string {
	return `将把「${coachName}」在 ${date} ${slotText(slot)} 设为不在场：该时段已有 ${count} 节被预约的私教课，会被取消并通知会员改约。`;
}

export function absentDayConfirmText({
	coachName,
	date,
	count,
}: {
	coachName: string;
	date: string;
	count: number;
}): string {
	return `将把「${coachName}」在 ${date} 的全部时段设为不在场：当天已有 ${count} 节被预约的私教课，会被取消并通知会员改约。`;
}

export function dayHeading(date: string): string {
	const day = new Date(`${date}T00:00:00`);
	if (Number.isNaN(day.getTime())) return date;
	return `${day.getMonth() + 1}月${day.getDate()}日 周${WEEKDAY_CHARS[day.getDay()]}`;
}

export function slotText(slot: { start_text: string; end_text: string }): string {
	return `${slot.start_text} - ${slot.end_text}`;
}
