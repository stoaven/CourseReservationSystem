import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { ConfirmDialog, Field, LoadError, PageSkeleton, SubmitError, SuccessNotice } from "@/components/feedback";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { coachesQuery } from "@/lib/api/coaches";
import { localToday } from "@/lib/boats";
import {
	absentDayConfirmText,
	absentSlotConfirmText,
	COACH_STATE_LABEL,
	COACHES_INTRO,
	type CoachesData,
	type CoachState,
	coachRangeSchema,
	coachStateOf,
	dayHeading,
	EMPTY_RANGE_TEXT,
	nextCoachState,
	privateCount,
	privateCountForDay,
	slotText,
} from "@/lib/coaches";
import { collectFieldErrors } from "@/lib/forms";
import { useNotice, useSubmit } from "@/lib/submit";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authed/coaches")({
	component: CoachesPage,
});

type Coach = CoachesData["coaches"][number];
type Slot = CoachesData["days"][number]["slots"][number];
type Day = CoachesData["days"][number];

type Action =
	| { kind: "slot"; coach: Coach; date: string; slot: Slot; state: CoachState }
	| { kind: "day"; coach: Coach; date: string; present: boolean };

const STATE_TONE: Record<CoachState, string> = {
	available: "bg-secondary text-secondary-foreground",
	present_only: "bg-muted text-muted-foreground",
	absent: "bg-destructive/10 text-destructive",
};

/** 档期变动后首页统计也可能变（不在场会取消私教课），一并刷新。 */
async function invalidateCoaches(queryClient: QueryClient) {
	await Promise.all([
		queryClient.invalidateQueries({ queryKey: ["coaches"] }),
		queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
	]);
}

function CoachesPage() {
	const [range, setRange] = useState(() => ({ start: localToday(), end: localToday() }));
	const coaches = useQuery(coachesQuery(range.start, range.end));
	const notice = useNotice();

	return (
		<>
			<PageHeader title="教练与档期" subtitle="按日分块的教练 × 时段矩阵" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			<RangeForm onApply={setRange} />
			{coaches.isPending && <PageSkeleton />}
			{coaches.error && <LoadError error={coaches.error} onRetry={() => void coaches.refetch()} />}
			{coaches.data && <Matrix data={coaches.data} notify={notice.show} />}
		</>
	);
}

function RangeForm({ onApply }: { onApply: (range: { start: string; end: string }) => void }) {
	const [start, setStart] = useState(localToday());
	const [end, setEnd] = useState(localToday());
	const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

	function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = coachRangeSchema.safeParse({ start, end });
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
				<CardDescription className="leading-relaxed">{COACHES_INTRO}</CardDescription>
			</CardHeader>
			<CardContent>
				<form
					onSubmit={onSubmit}
					className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_auto] md:items-start"
					noValidate
				>
					<Field id="coach-range-start" label="开始日期" error={fieldErrors.start}>
						<Input id="coach-range-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
					</Field>
					<Field id="coach-range-end" label="结束日期" error={fieldErrors.end}>
						<Input id="coach-range-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
					</Field>
					<Button type="submit">查询</Button>
				</form>
			</CardContent>
		</Card>
	);
}

function Matrix({ data, notify }: { data: CoachesData; notify: (message: string) => void }) {
	const queryClient = useQueryClient();
	const [pending, setPending] = useState<Action | null>(null);

	async function applyAction(action: Action) {
		if (action.kind === "slot") {
			await api.PUT("/api/admin/coaches/{coach_id}/slots", {
				params: { path: { coach_id: action.coach.id } },
				body: { time_slot_id: action.slot.id, state: action.state },
			});
		} else {
			await api.POST("/api/admin/coaches/{coach_id}/presence", {
				params: { path: { coach_id: action.coach.id } },
				body: { date: action.date, present: action.present },
			});
		}
		await invalidateCoaches(queryClient);
	}

	const submit = useSubmit({
		mutationFn: async (action: Action) => {
			await applyAction(action);
			notify(actionText(action));
		},
	});

	function pickSlot(coach: Coach, date: string, slot: Slot) {
		const state = nextCoachState(coachStateOf(data, coach.id, slot.id));
		const action: Action = { kind: "slot", coach, date, slot, state };
		if (state === "absent" && privateCount(data, coach.id, slot.id) > 0) setPending(action);
		else void submit.run(action);
	}

	function pickAbsentDay(coach: Coach, date: string) {
		const action: Action = { kind: "day", coach, date, present: false };
		const day = data.days.find((d) => d.date === date);
		if (day && privateCountForDay(data, coach.id, day) > 0) setPending(action);
		else void submit.run(action);
	}

	function confirmText(action: Action | null): string | undefined {
		if (!action) return undefined;
		const day = data.days.find((d) => d.date === action.date);
		const count =
			action.kind === "slot"
				? privateCount(data, action.coach.id, action.slot.id)
				: day
					? privateCountForDay(data, action.coach.id, day)
					: 0;
		const args = { coachName: action.coach.name, date: action.date, count };
		return action.kind === "slot" ? absentSlotConfirmText({ ...args, slot: action.slot }) : absentDayConfirmText(args);
	}

	if (data.days.length === 0) return <p className="text-muted-foreground text-sm">{EMPTY_RANGE_TEXT}</p>;

	return (
		<div className="flex flex-col gap-6">
			<Legend />
			{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
			{data.days.map((day) => (
				<DayCard
					key={day.date}
					day={day}
					data={data}
					onSlot={pickSlot}
					onAbsentDay={pickAbsentDay}
					onPresentDay={(coach) => void submit.run({ kind: "day", coach, date: day.date, present: true })}
				/>
			))}
			<ConfirmDialog
				open={pending !== null}
				onOpenChange={(open) => {
					if (!open) setPending(null);
				}}
				title={pending?.kind === "day" ? "全天不在场" : "设为不在场"}
				description={confirmText(pending)}
				confirmText="确认设为不在场"
				onConfirm={async () => {
					if (!pending) return;
					await applyAction(pending);
					notify(actionText(pending));
				}}
			/>
		</div>
	);
}

function actionText(action: Action): string {
	const when =
		action.kind === "slot" ? `${dayHeading(action.date)} ${slotText(action.slot)}` : `${dayHeading(action.date)} 全天`;
	const state =
		action.kind === "slot"
			? COACH_STATE_LABEL[action.state]
			: action.present
				? COACH_STATE_LABEL.available
				: COACH_STATE_LABEL.absent;
	return `已把 ${action.coach.name} ${when} 设为${state}`;
}

function Legend() {
	return (
		<div className="flex flex-wrap items-center gap-3 text-sm">
			<span className="text-muted-foreground">图例：</span>
			{(Object.keys(COACH_STATE_LABEL) as CoachState[]).map((state) => (
				<span
					key={state}
					className={cn("inline-flex items-center rounded-md px-2 py-0.5 font-medium", STATE_TONE[state])}
				>
					{COACH_STATE_LABEL[state]}
				</span>
			))}
		</div>
	);
}

function DayCard({
	day,
	data,
	onSlot,
	onAbsentDay,
	onPresentDay,
}: {
	day: Day;
	data: CoachesData;
	onSlot: (coach: Coach, date: string, slot: Slot) => void;
	onAbsentDay: (coach: Coach, date: string) => void;
	onPresentDay: (coach: Coach) => void;
}) {
	return (
		<Card className="gap-4">
			<CardHeader>
				<CardTitle className="text-base">{dayHeading(day.date)}</CardTitle>
				<CardDescription>{day.slots.length} 个时段</CardDescription>
			</CardHeader>
			<CardContent>
				<Table>
					<TableHeader>
						<TableRow>
							<TableHead className="sticky left-0 bg-card">教练</TableHead>
							{day.slots.map((slot) => (
								<TableHead key={slot.id} className="text-center">
									{slotText(slot)}
								</TableHead>
							))}
							<TableHead className="text-center">全日</TableHead>
						</TableRow>
					</TableHeader>
					<TableBody>
						{data.coaches.map((coach) => (
							<TableRow key={coach.id}>
								<TableCell className="sticky left-0 bg-card font-medium">{coach.name}</TableCell>
								{day.slots.map((slot) => (
									<TableCell key={slot.id} className="p-2 text-center">
										<StateCell coach={coach} slot={slot} data={data} onClick={() => onSlot(coach, day.date, slot)} />
									</TableCell>
								))}
								<TableCell className="p-2 text-center">
									<div className="flex justify-center gap-1">
										<Button variant="outline" size="sm" onClick={() => onPresentDay(coach)}>
											全天可约
										</Button>
										<Button variant="ghost" size="sm" onClick={() => onAbsentDay(coach, day.date)}>
											全天不在
										</Button>
									</div>
								</TableCell>
							</TableRow>
						))}
					</TableBody>
				</Table>
			</CardContent>
		</Card>
	);
}

function StateCell({
	coach,
	slot,
	data,
	onClick,
}: {
	coach: Coach;
	slot: Slot;
	data: CoachesData;
	onClick: () => void;
}) {
	const state = coachStateOf(data, coach.id, slot.id);
	const next = nextCoachState(state);
	const count = privateCount(data, coach.id, slot.id);
	return (
		<button
			type="button"
			onClick={onClick}
			aria-label={`${coach.name} ${slotText(slot)} ${COACH_STATE_LABEL[state]}，点击切换为${COACH_STATE_LABEL[next]}`}
			title={`点击切换为${COACH_STATE_LABEL[next]}`}
			className={cn(
				"inline-flex cursor-pointer flex-col items-center rounded-md px-3 py-1.5 text-sm font-medium transition-opacity hover:opacity-80",
				STATE_TONE[state],
			)}
		>
			<span>{COACH_STATE_LABEL[state]}</span>
			{count > 0 && <span className="text-xs font-normal opacity-80">已约 {count} 节私教</span>}
		</button>
	);
}
