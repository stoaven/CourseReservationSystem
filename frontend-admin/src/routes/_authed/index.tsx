import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { LoadError, PageSkeleton } from "@/components/feedback";
import { PageHeader, SectionHeading } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type Dashboard, type DashboardGroup, type DashboardRow, dashboardQuery } from "@/lib/api/dashboard";
import { homeEmptyText, visibleGroups } from "@/lib/dashboard";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authed/")({
	component: HomePage,
});

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

function todayText() {
	const now = new Date();
	return `${now.getFullYear()}年${now.getMonth() + 1}月${now.getDate()}日 周${WEEKDAYS[now.getDay()]}`;
}

function statItems(data: Dashboard) {
	return [
		{ label: "今日预约", value: data.stats.booking_count },
		{ label: "今日课次", value: data.stats.slot_count },
		{ label: "在册艇", value: data.stats.boat_count },
		{ label: "会员", value: data.stats.member_count },
		{ label: "我的未读消息", value: data.stats.unread },
	];
}

function HomePage() {
	const dashboard = useQuery(dashboardQuery);
	const [showCancelled, setShowCancelled] = useState(false);
	const data = dashboard.data;
	const groups = data ? visibleGroups(data.groups, showCancelled) : [];
	const emptyText = data
		? homeEmptyText({ slotCount: data.slots.length, groupCount: data.groups.length, visibleCount: groups.length })
		: undefined;

	return (
		<>
			<PageHeader title="首页" subtitle={todayText()} />
			{dashboard.isPending && <PageSkeleton />}
			{dashboard.isError && <LoadError error={dashboard.error} onRetry={() => void dashboard.refetch()} />}
			{data && (
				<div className="flex flex-col gap-8">
					<section className="flex flex-col gap-3">
						<SectionHeading title="今日概览" />
						<div className="grid grid-cols-2 gap-3 md:grid-cols-5">
							{statItems(data).map((item) => (
								<Card key={item.label} className="gap-1 py-4">
									<CardHeader className="px-4">
										<CardDescription>{item.label}</CardDescription>
									</CardHeader>
									<CardContent className="px-4">
										<div className="text-3xl font-bold tabular-nums">{item.value}</div>
									</CardContent>
								</Card>
							))}
						</div>
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="今日的预约">
							<Label className="flex items-center gap-2 text-sm font-normal">
								<Checkbox checked={showCancelled} onCheckedChange={(checked) => setShowCancelled(checked === true)} />
								显示已全部取消的时段
							</Label>
						</SectionHeading>
						{emptyText ? (
							<Card>
								<CardContent className="text-muted-foreground">{emptyText}</CardContent>
							</Card>
						) : (
							groups.map((group) => <BookingGroupCard key={group.slot.id} group={group} />)
						)}
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="今日可预约时段" />
						<Card className="gap-4">
							{data.slots.length === 0 ? (
								<CardContent className="text-muted-foreground">今日暂无课次</CardContent>
							) : (
								<CardContent className="grid grid-cols-2 gap-2 md:block">
									{data.slots.map((slot) => (
										<div
											key={slot.id}
											className="rounded-md border px-3 py-2 text-sm tabular-nums md:mb-2 md:mr-2 md:inline-block"
										>
											{slot.start_text} - {slot.end_text}
										</div>
									))}
								</CardContent>
							)}
						</Card>
					</section>
				</div>
			)}
		</>
	);
}

function BookingGroupCard({ group }: { group: DashboardGroup }) {
	return (
		<Card className="gap-4">
			<CardHeader>
				<CardTitle className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-lg">
					<span className="tabular-nums">
						{group.slot.start_text} - {group.slot.end_text}
					</span>
					<span className="text-muted-foreground text-sm font-normal">{group.active_count} 人次</span>
					{group.cancelled_count > 0 && (
						<span className="text-destructive text-sm font-normal">{group.cancelled_count} 条已取消</span>
					)}
				</CardTitle>
			</CardHeader>
			<CardContent>
				<Table className="hidden md:table">
					<TableHeader>
						<TableRow>
							<TableHead>艇号</TableHead>
							<TableHead>座位</TableHead>
							<TableHead>会员</TableHead>
							<TableHead>艇型</TableHead>
							<TableHead>课程类型</TableHead>
							<TableHead>预约时间</TableHead>
							<TableHead className="text-right">状态</TableHead>
						</TableRow>
					</TableHeader>
					<TableBody>
						{group.rows.map((row) => (
							<TableRow key={row.id} className={cn(row.status === "cancelled" && "text-muted-foreground")}>
								<TableCell className="tabular-nums">{row.boat_code || "-"}</TableCell>
								<TableCell className="tabular-nums">{row.seat_no ? `#${row.seat_no}` : "-"}</TableCell>
								<TableCell>{row.member_name}</TableCell>
								<TableCell>{row.boat_type}</TableCell>
								<TableCell>{row.course_type}</TableCell>
								<TableCell className="whitespace-nowrap tabular-nums">{row.create_time}</TableCell>
								<TableCell className="text-right">
									<StatusBadge statusText={row.status_text} />
								</TableCell>
							</TableRow>
						))}
					</TableBody>
				</Table>
				<ul className="flex flex-col gap-2 md:hidden">
					{group.rows.map((row) => (
						<BookingRowCard key={row.id} row={row} />
					))}
				</ul>
			</CardContent>
		</Card>
	);
}

function BookingRowCard({ row }: { row: DashboardRow }) {
	const meta = [row.course_type, row.boat_type || "-", row.boat_code, row.seat_no ? `#${row.seat_no}` : null]
		.filter(Boolean)
		.join(" · ");
	return (
		<li
			className={cn(
				"flex items-start justify-between gap-3 rounded-lg border px-3 py-2",
				row.status === "cancelled" && "text-muted-foreground",
			)}
		>
			<div className="min-w-0">
				<div className="font-medium">{row.member_name}</div>
				<div className="text-muted-foreground text-sm">{meta}</div>
			</div>
			<StatusBadge statusText={row.status_text} />
		</li>
	);
}
