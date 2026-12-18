import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { ConfirmDialog, Field, LoadError, PageSkeleton, SubmitError, SuccessNotice } from "@/components/feedback";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import {
	ATTEND_ACTIONS,
	ATTEND_STAT_LABELS,
	type AttendanceAction,
	type AttendanceData,
	type AttendanceDay,
	type AttendanceRow,
	type AttendanceSlot,
	attendanceQuery,
	attendanceRangeSchema,
	cancelConfirmText,
	EMPTY_TEXT,
	rowActionText,
	statusTone,
} from "@/lib/attendance";
import { localToday } from "@/lib/boats";
import { collectFieldErrors } from "@/lib/forms";
import { useNotice, useSubmit } from "@/lib/submit";
import { cn, dateWithWeekday } from "@/lib/utils";

export const Route = createFileRoute("/_authed/attendance")({
	component: AttendancePage,
});

const INTRO = "按日期范围查看签到情况；可在这里为会员签到、标缺勤或取消预约，已取消的只计入统计、不再列出。";

type Pending = { action: AttendanceAction; row: AttendanceRow; date: string; slot: AttendanceSlot };

function AttendancePage() {
	const [range, setRange] = useState(() => ({ start: localToday(), end: localToday() }));
	const attendance = useQuery(attendanceQuery(range.start, range.end));
	const notice = useNotice();

	return (
		<>
			<PageHeader title="考勤报表" subtitle="签到、缺勤与取消" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			<RangeForm onApply={setRange} />
			{attendance.isPending && <PageSkeleton />}
			{attendance.error && <LoadError error={attendance.error} onRetry={() => void attendance.refetch()} />}
			{attendance.data && <Report data={attendance.data} notify={notice.show} />}
		</>
	);
}

function RangeForm({ onApply }: { onApply: (range: { start: string; end: string }) => void }) {
	const [start, setStart] = useState(localToday());
	const [end, setEnd] = useState(localToday());
	const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

	function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = attendanceRangeSchema.safeParse({ start, end });
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		onApply(parsed.data);
	}

	return (
		<Card className="gap-4">
			<CardHeader>
				<CardDescription className="leading-relaxed">{INTRO}</CardDescription>
			</CardHeader>
			<CardContent>
				<form
					onSubmit={onSubmit}
					className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_auto] md:items-start"
					noValidate
				>
					<Field id="attendance-start" label="开始日期" error={fieldErrors.start}>
						<Input id="attendance-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
					</Field>
					<Field id="attendance-end" label="结束日期" error={fieldErrors.end}>
						<Input id="attendance-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
					</Field>
					<Button type="submit">查询</Button>
				</form>
			</CardContent>
		</Card>
	);
}

function Report({ data, notify }: { data: AttendanceData; notify: (message: string) => void }) {
	const queryClient = useQueryClient();
	const [pending, setPending] = useState<Pending | null>(null);

	async function apply(action: AttendanceAction, row: AttendanceRow) {
		const path = { booking_id: row.id } as const;
		if (action === "checkin") await api.POST("/api/admin/attendance/{booking_id}/checkin", { params: { path } });
		else if (action === "absent") await api.POST("/api/admin/attendance/{booking_id}/absent", { params: { path } });
		else await api.POST("/api/admin/attendance/{booking_id}/cancel", { params: { path } });
		await Promise.all([
			queryClient.invalidateQueries({ queryKey: ["attendance"] }),
			queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
		]);
	}

	const submit = useSubmit({
		mutationFn: async (target: Pending) => {
			await apply(target.action, target.row);
			notify(rowActionText(target.action, target.row));
		},
	});

	function pick(action: AttendanceAction, row: AttendanceRow, date: string, slot: AttendanceSlot) {
		const target = { action, row, date, slot };
		if (action === "cancel") setPending(target);
		else void submit.run(target);
	}

	if (data.days.length === 0) {
		return (
			<div className="flex flex-col gap-6">
				<Counts data={data} />
				<p className="text-muted-foreground text-sm">{EMPTY_TEXT}</p>
			</div>
		);
	}

	return (
		<div className="flex flex-col gap-6">
			<Counts data={data} />
			{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
			{data.days.map((day) => (
				<DayCard key={day.date} day={day} onPick={pick} />
			))}
			<ConfirmDialog
				open={pending !== null}
				onOpenChange={(open) => {
					if (!open) setPending(null);
				}}
				title="取消预约"
				description={
					pending
						? cancelConfirmText({
								memberName: pending.row.member_name,
								date: dateWithWeekday(pending.date),
								slot: `${pending.slot.start_text} - ${pending.slot.end_text}`,
							})
						: undefined
				}
				confirmText="取消预约"
				onConfirm={async () => {
					if (!pending) return;
					await apply(pending.action, pending.row);
					notify(rowActionText(pending.action, pending.row));
				}}
			/>
		</div>
	);
}

function Counts({ data }: { data: AttendanceData }) {
	return (
		<div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-5">
			{ATTEND_STAT_LABELS.map(({ key, label }) => (
				<div key={key} className="flex flex-col gap-1 rounded-lg border p-4">
					<span className="text-2xl font-semibold tabular-nums">{data.counts[key]}</span>
					<span className="text-muted-foreground text-sm">{label}</span>
				</div>
			))}
		</div>
	);
}

function DayCard({
	day,
	onPick,
}: {
	day: AttendanceDay;
	onPick: (action: AttendanceAction, row: AttendanceRow, date: string, slot: AttendanceSlot) => void;
}) {
	return (
		<Card className="gap-4">
			<CardHeader>
				<CardTitle className="text-base">{dateWithWeekday(day.date)}</CardTitle>
				<CardDescription>{day.count} 条预约</CardDescription>
			</CardHeader>
			<CardContent className="flex flex-col gap-6">
				{day.slots.map((slot) => (
					<div key={slot.slot_id} className="flex flex-col gap-2">
						<h3 className="text-sm font-medium">
							{slot.start_text} - {slot.end_text}
							<span className="text-muted-foreground font-normal"> · {slot.count} 人</span>
						</h3>
						<Table>
							<TableHeader>
								<TableRow>
									<TableHead className="sticky left-0 bg-card">会员</TableHead>
									<TableHead>课程</TableHead>
									<TableHead>教练</TableHead>
									<TableHead>艇</TableHead>
									<TableHead>结果</TableHead>
									<TableHead>签到人</TableHead>
									<TableHead className="text-right">操作</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{slot.rows.map((row) => (
									<TableRow key={row.id}>
										<TableCell className="sticky left-0 bg-card font-medium">{row.member_name}</TableCell>
										<TableCell>{row.course_type}</TableCell>
										<TableCell>{row.coach_name || "—"}</TableCell>
										<TableCell className="whitespace-nowrap">{row.boat_label || "—"}</TableCell>
										<TableCell>
											<span
												className={cn(
													"inline-flex items-center rounded-md px-2 py-0.5 text-sm font-medium whitespace-nowrap",
													statusTone(row.status),
												)}
											>
												{row.status_text}
											</span>
										</TableCell>
										<TableCell>{row.checker_name || "—"}</TableCell>
										<TableCell className="text-right">
											<div className="flex justify-end gap-1">
												{ATTEND_ACTIONS.filter((a) => row.allowed_actions.includes(a.action)).map((a) => (
													<Button
														key={a.action}
														variant={a.action === "checkin" ? "outline" : "ghost"}
														size="sm"
														onClick={() => onPick(a.action, row, day.date, slot)}
													>
														{a.label}
													</Button>
												))}
											</div>
										</TableCell>
									</TableRow>
								))}
							</TableBody>
						</Table>
					</div>
				))}
			</CardContent>
		</Card>
	);
}
