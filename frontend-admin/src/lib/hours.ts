import { z } from "zod";
import type { components } from "@/lib/api/schema";

export type HoursData = components["schemas"]["HoursResponse"];
export type WindowView = components["schemas"]["WindowView"];
export type DatedWindow = components["schemas"]["DatedWindow"];
export type ExceptionView = components["schemas"]["ExceptionView"];
export type SlotDay = components["schemas"]["SlotDay"];
export type UpcomingSlot = components["schemas"]["UpcomingSlot"];
export type WindowBody = components["schemas"]["ClubHoursCreate"];
export type ExceptionBody = components["schemas"]["ExceptionCreate"];

export const WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
export const WEEKLY_DEFAULTS = { start_time: "08:00", end_time: "12:00" };
export const DATED_DEFAULTS = { start_time: "07:00", end_time: "11:00" };
export const EXCEPTION_MODES = [
	{ value: "closed", label: "关闭当日" },
	{ value: "extra", label: "加开时段" },
];
export const GENERATE_DAYS_DEFAULT = 7;
export const GENERATE_DAYS_MIN = 1;
export const GENERATE_DAYS_MAX = 60;
export const UPCOMING_DAYS = 7;
const SLOT_MINUTES = 120;

export const HOURS_INTRO_1 =
	"同一日期的窗口重叠时按优先级取：日期例外 > 日期设置 > 星期几设置。高优先级窗口覆盖重叠部分，低优先级只保留未被覆盖的剩余段（不足 2 小时或不是 2 小时整数倍时丢弃）。「关闭当日」例外优先级最高，直接整日不开放。";
export const HOURS_INTRO_2 =
	"同一星期几、同一开始时间只能有一条窗口：生效日期相同再提交一次等于修改它的结束时间；生效日期不同（例如长期窗口和临时窗口）会被拒绝，不会互相覆盖。";
export const WEEKLY_EMPTY_TEXT = "尚未配置长期窗口";
export const DATED_EMPTY_TEXT = "尚未配置日期窗口";
export const EXCEPTION_EMPTY_TEXT = "暂无例外";
export const SLOTS_EMPTY_TEXT = `未来 ${UPCOMING_DAYS} 天还没有时间片，点上方「立即生成」`;

const timeString = z.string().regex(/^\d{2}:\d{2}$/, "请填写时间");
const dateString = z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "请填写日期");
const optionalDateString = z
	.string()
	.regex(/^(\d{4}-\d{2}-\d{2})?$/, "请填写日期")
	.default("");

export function windowDurationMinutes(start: string, end: string): number {
	const toMinutes = (value: string) => {
		const [hour, minute] = value.split(":").map(Number);
		return (hour ?? 0) * 60 + (minute ?? 0);
	};
	const startMin = toMinutes(start);
	const endMin = toMinutes(end);
	return endMin <= startMin ? endMin + 24 * 60 - startMin : endMin - startMin;
}

function durationIssue(values: { start_time: string; end_time: string }, ctx: z.RefinementCtx) {
	if (
		values.start_time &&
		values.end_time &&
		windowDurationMinutes(values.start_time, values.end_time) % SLOT_MINUTES !== 0
	) {
		ctx.addIssue({ code: "custom", path: ["end_time"], message: "窗口时长必须为 2 小时的整数倍" });
	}
}

function datedRangeIssue(values: { valid_from?: string; valid_to?: string }, ctx: z.RefinementCtx) {
	const { valid_from: from, valid_to: to } = values;
	if (Boolean(from) !== Boolean(to)) {
		ctx.addIssue({ code: "custom", path: ["valid_to"], message: "临时窗口须同时填写生效起止日期" });
	} else if (from && to && to < from) {
		ctx.addIssue({ code: "custom", path: ["valid_to"], message: "生效结束日期不能早于开始日期" });
	}
}

export const windowFormSchema = z
	.object({
		weekday: z.number().int().min(0).max(6, "请选择星期"),
		start_time: timeString,
		end_time: timeString,
		valid_from: optionalDateString,
		valid_to: optionalDateString,
	})
	.superRefine(durationIssue)
	.superRefine(datedRangeIssue);

export type WindowFormValues = z.infer<typeof windowFormSchema>;

function extraIssue(values: { mode: string; start_time: string; end_time: string }, ctx: z.RefinementCtx) {
	if (values.mode !== "extra") return;
	if (!values.start_time || !values.end_time) {
		ctx.addIssue({ code: "custom", path: ["end_time"], message: "加开时段必须指定起止时间" });
	}
}

export const exceptionFormSchema = z
	.object({
		date: dateString,
		mode: z.enum(["closed", "extra"]),
		start_time: z.string(),
		end_time: z.string(),
	})
	.superRefine(extraIssue)
	.superRefine(durationIssue);

export type ExceptionFormValues = z.infer<typeof exceptionFormSchema>;

function daysIssue(values: { days: string }, ctx: z.RefinementCtx) {
	const days = Number(values.days);
	if (values.days === "" || !Number.isInteger(days) || days < GENERATE_DAYS_MIN || days > GENERATE_DAYS_MAX) {
		ctx.addIssue({
			code: "custom",
			path: ["days"],
			message: `天数须为 ${GENERATE_DAYS_MIN} 到 ${GENERATE_DAYS_MAX} 的整数`,
		});
	}
}

export const generateFormSchema = z.object({ days: z.string().trim() }).superRefine(daysIssue);

export type GenerateFormValues = z.infer<typeof generateFormSchema>;

export function toWindowBody(values: WindowFormValues): WindowBody {
	return {
		weekday: values.weekday,
		start_time: values.start_time,
		end_time: values.end_time,
		enabled: true,
		valid_from: values.valid_from || null,
		valid_to: values.valid_to || null,
	};
}

export function toExceptionBody(values: ExceptionFormValues): ExceptionBody {
	const extra = values.mode === "extra";
	return {
		date: values.date,
		mode: values.mode,
		start_time: extra ? values.start_time : null,
		end_time: extra ? values.end_time : null,
	};
}

export function windowText(window: { start_time: string; end_time: string }): string {
	return `${window.start_time} - ${window.end_time}`;
}

export function slotText(slot: { start_text: string; end_text: string }): string {
	return `${slot.start_text} - ${slot.end_text}`;
}

export function exceptionTimeText(exception: Pick<ExceptionView, "mode" | "start_time" | "end_time">): string {
	return exception.mode === "extra" && exception.start_time && exception.end_time
		? `${exception.start_time} - ${exception.end_time}`
		: "—";
}

export function deleteWindowText(window: { weekday_text: string; start_time: string; end_time: string }): string {
	return `将删除 ${window.weekday_text} ${windowText(window)} 的窗口，删除后不可恢复。已生成的时间片不会自动清理，需要在下方的时段列表里逐个删除。`;
}

export function deleteExceptionText(exception: ExceptionView): string {
	const what =
		exception.mode === "extra" && exception.start_time && exception.end_time
			? `${exception.mode_text} ${exceptionTimeText(exception)}`
			: exception.mode_text;
	return `将删除 ${exception.date} 的例外（${what}），删除后不可恢复。已生成的时间片不会自动清理。`;
}

export function deleteSlotText(date: string, slot: { start_text: string; end_text: string }): string {
	return `将删除 ${date} ${slotText(slot)} 的时间片，删除后不可恢复；该时段的艇额度与教练档期一并清除。`;
}

export function generatedText(count: number): string {
	return `本次生成 ${count} 个时间片`;
}

export function weekdaysWithWindows(weekly: HoursData["weekly"]): HoursData["weekly"] {
	return weekly.filter((group) => group.windows.length > 0);
}
