import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useRouter } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { AnnouncementForm } from "@/components/announcement-form";
import { ConfirmDialog, LoadError, PageSkeleton, SuccessNotice } from "@/components/feedback";
import { PageHeader, SectionHeading } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
	type AnnouncementForm as AnnouncementFormValues,
	type AnnouncementItem,
	deleteAnnouncementText,
	EMPTY_TEXT,
	emptyAnnouncementForm,
	publishedText,
	scopeText,
	toAnnouncementBody,
} from "@/lib/announcements";
import { api } from "@/lib/api";
import { announcementsQuery } from "@/lib/api/announcements";
import { boatTypesQuery } from "@/lib/api/boats";
import { useNotice } from "@/lib/submit";

export const Route = createFileRoute("/_authed/announcements")({
	validateSearch: (search: Record<string, unknown>): { saved?: string } => ({
		saved: typeof search.saved === "string" ? search.saved : undefined,
	}),
	component: AnnouncementsPage,
});

function AnnouncementsPage() {
	const queryClient = useQueryClient();
	const announcements = useQuery(announcementsQuery);
	const types = useQuery(boatTypesQuery);
	const notice = useNotice();
	const [removing, setRemoving] = useState<AnnouncementItem | null>(null);

	const [formVersion, setFormVersion] = useState(0);
	const { saved } = Route.useSearch();
	const router = useRouter();

	// 从编辑页回来时带 saved，显示一次「已保存」后把参数从地址栏去掉
	useEffect(() => {
		if (!saved) return;
		notice.show(`已保存「${saved}」`);
		void router.navigate({ to: "/announcements", search: {}, replace: true });
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [saved, router.navigate, notice.show]);

	async function publishItem(values: AnnouncementFormValues) {
		await api.POST("/api/admin/announcements", { body: toAnnouncementBody(values) });
		await queryClient.invalidateQueries({ queryKey: ["announcements"] });
		notice.show(`已发布「${values.title.trim()}」`);
		setFormVersion((n) => n + 1);
	}

	async function removeItem(item: AnnouncementItem) {
		await api.DELETE("/api/admin/announcements/{ann_id}", { params: { path: { ann_id: item.id } } });
		await queryClient.invalidateQueries({ queryKey: ["announcements"] });
		notice.show(`已删除「${item.title}」`);
	}

	return (
		<>
			<PageHeader title="公告" subtitle="发布、置顶与强提醒" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			<div className="flex flex-col gap-8">
				<section className="flex flex-col gap-3">
					<SectionHeading title="发布公告" />
					<Card className="gap-4">
						<CardHeader>
							<CardDescription className="leading-relaxed">
								发布后立即对范围内会员可见。置顶的公告排在公告板最前；强提醒会在会员下次登录时弹出。
							</CardDescription>
						</CardHeader>
						<CardContent>
							<AnnouncementForm
								key={formVersion}
								initial={emptyAnnouncementForm()}
								boatTypes={types.data ?? []}
								submitLabel="发布"
								pendingLabel="发布中…"
								onSubmit={publishItem}
							/>
						</CardContent>
					</Card>
				</section>

				<section className="flex flex-col gap-3">
					<SectionHeading title="公告列表" />
					{announcements.isPending && <PageSkeleton />}
					{announcements.error && (
						<LoadError error={announcements.error} onRetry={() => void announcements.refetch()} />
					)}
					{announcements.data && <AnnouncementList items={announcements.data} onRemove={(item) => setRemoving(item)} />}
				</section>
			</div>

			<ConfirmDialog
				open={removing !== null}
				onOpenChange={(open) => {
					if (!open) setRemoving(null);
				}}
				title="删除公告"
				description={removing ? deleteAnnouncementText(removing.title) : undefined}
				confirmText="删除"
				onConfirm={async () => {
					if (removing) await removeItem(removing);
				}}
			/>
		</>
	);
}

function AnnouncementList({
	items,
	onRemove,
}: {
	items: AnnouncementItem[];
	onRemove: (item: AnnouncementItem) => void;
}) {
	if (items.length === 0) return <p className="text-muted-foreground text-sm">{EMPTY_TEXT}</p>;
	return (
		<Card className="gap-4">
			<CardContent>
				<Table className="hidden md:table">
					<TableHeader>
						<TableRow>
							<TableHead>标题</TableHead>
							<TableHead>范围</TableHead>
							<TableHead>发布时间</TableHead>
							<TableHead>发布人</TableHead>
							<TableHead>置顶</TableHead>
							<TableHead>强提醒</TableHead>
							<TableHead className="text-right">操作</TableHead>
						</TableRow>
					</TableHeader>
					<TableBody>
						{items.map((item) => (
							<TableRow key={item.id}>
								<TableCell className="font-medium">{item.title}</TableCell>
								<TableCell>{scopeText(item.scope_type, item.scope_value)}</TableCell>
								<TableCell className="whitespace-nowrap">{publishedText(item.published_at)}</TableCell>
								<TableCell>{item.publisher_name}</TableCell>
								<TableCell>{item.pinned ? "是" : ""}</TableCell>
								<TableCell>{item.strong_alert ? "是" : ""}</TableCell>
								<TableCell className="text-right">
									<RowActions item={item} onRemove={onRemove} />
								</TableCell>
							</TableRow>
						))}
					</TableBody>
				</Table>
				<ul className="flex flex-col gap-3 md:hidden">
					{items.map((item) => (
						<li key={item.id} className="flex flex-col gap-2 rounded-lg border p-3">
							<div className="font-medium">{item.title}</div>
							<div className="text-muted-foreground flex flex-wrap gap-x-3 gap-y-1 text-sm">
								<span>{scopeText(item.scope_type, item.scope_value)}</span>
								<span>{publishedText(item.published_at)}</span>
								{item.pinned && <span>置顶</span>}
								{item.strong_alert && <span>强提醒</span>}
							</div>
							<RowActions item={item} onRemove={onRemove} />
						</li>
					))}
				</ul>
			</CardContent>
		</Card>
	);
}

function RowActions({ item, onRemove }: { item: AnnouncementItem; onRemove: (item: AnnouncementItem) => void }) {
	return (
		<div className="flex justify-end gap-2">
			<Button
				variant="outline"
				size="sm"
				className="min-h-11 md:min-h-0"
				nativeButton={false}
				render={<Link to="/announcements/$id/edit" params={{ id: String(item.id) }} />}
			>
				修改
			</Button>
			<Button variant="ghost" size="sm" className="min-h-11 md:min-h-0" onClick={() => onRemove(item)}>
				删除
			</Button>
		</div>
	);
}
