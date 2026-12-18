import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { paths } from "@/lib/api/schema";
import { dateRangeSchema } from "@/lib/forms";

export type AttendanceData = NonNullable<
	paths["/api/admin/attendance"]["get"]["responses"][200]["content"]["application/json"]
>;
export type AttendanceRow = AttendanceData["days"][number]["slots"][number]["rows"][number];
export type AttendanceSlot = AttendanceData["days"][number]["slots"][number];
export type AttendanceDay = AttendanceData["days"][number];
export type AttendanceAction = "checkin" | "absent" | "cancel";

export const attendanceRangeSchema = dateRangeSchema;

export const attendanceQuery = (start: string, end: string) =>
	queryOptions({
		queryKey: ["attendance", start, end],
		queryFn: async () => {
			const { data } = await api.GET("/api/admin/attendance", { params: { query: { start, end } } });
			if (!data) throw new Error("没有取到考勤数据");
			return data;
		},
	});

export const STAT_KEYS = ["attended", "absent", "adjusted", "booked", "cancelled"] as const;

const STAT_LABEL: Record<(typeof STAT_KEYS)[number], string> = {
	attended: "已签到",
	absent: "缺勤",
	adjusted: "教练调整",
	booked: "未核销",
	cancelled: "已取消",
};

export const ATTEND_STAT_LABELS = STAT_KEYS.map((key) => ({ key, label: STAT_LABEL[key] }));

export const ATTEND_ACTIONS: { action: AttendanceAction; label: string }[] = [
	{ action: "checkin", label: "签到" },
	{ action: "absent", label: "缺勤" },
	{ action: "cancel", label: "取消" },
];

export const EMPTY_TEXT = "所选范围没有预约记录";

export function cancelConfirmText({
	memberName,
	date,
	slot,
}: {
	memberName: string;
	date: string;
	slot: string;
}): string {
	return `将取消「${memberName}」在 ${date} ${slot} 的预约：座位会释放，会员会收到取消通知。`;
}

export function rowActionText(action: AttendanceAction, row: AttendanceRow): string {
	if (action === "checkin") return `已为「${row.member_name}」签到`;
	if (action === "absent") return `已把「${row.member_name}」标为缺勤`;
	return `已取消「${row.member_name}」的预约`;
}

const STATUS_TONE: Record<string, string> = {
	booked: "bg-muted text-muted-foreground",
	attended: "bg-secondary text-secondary-foreground",
	absent: "bg-destructive/10 text-destructive",
};

export function statusTone(status: string): string {
	return STATUS_TONE[status] ?? STATUS_TONE.booked;
}
