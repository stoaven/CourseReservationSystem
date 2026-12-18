export type StatusTone = "ok" | "todo" | "bad" | "mut";

const TONES: Record<string, StatusTone> = {
	已签到: "ok",
	已预约: "todo",
	未核销: "todo",
	缺勤: "bad",
	已取消: "bad",
	教练调整: "mut",
};

export function statusTone(statusText: string): StatusTone {
	return TONES[statusText] ?? "mut";
}

export const STATUS_TONE_CLASS: Record<StatusTone, string> = {
	ok: "border-transparent bg-primary text-primary-foreground",
	todo: "border-transparent bg-secondary text-secondary-foreground",
	bad: "border-transparent bg-destructive/10 text-destructive",
	mut: "border-transparent bg-muted text-muted-foreground",
};
