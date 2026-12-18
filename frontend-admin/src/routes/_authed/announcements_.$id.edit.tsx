import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { AnnouncementForm } from "@/components/announcement-form";
import { LoadError, PageSkeleton } from "@/components/feedback";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
	type AnnouncementForm as AnnouncementFormValues,
	type AnnouncementItem,
	announcementFormOf,
	publishedText,
	toAnnouncementBody,
} from "@/lib/announcements";
import { api } from "@/lib/api";
import { announcementsQuery } from "@/lib/api/announcements";
import { boatTypesQuery } from "@/lib/api/boats";

export const Route = createFileRoute("/_authed/announcements_/$id/edit")({
	component: EditAnnouncementPage,
});

function EditAnnouncementPage() {
	const { id } = Route.useParams();
	const announcements = useQuery(announcementsQuery);
	const types = useQuery(boatTypesQuery);
	const item = announcements.data?.find((a) => String(a.id) === id);

	return (
		<>
			<PageHeader title="修改公告" subtitle="发布时间与发布人保持不变" />
			{announcements.isPending && <PageSkeleton />}
			{announcements.error && <LoadError error={announcements.error} onRetry={() => void announcements.refetch()} />}
			{announcements.data && item && <EditCard item={item} boatTypes={types.data ?? []} />}
			{announcements.data && !item && (
				<Card className="gap-4">
					<CardHeader>
						<CardTitle className="text-base">公告不存在</CardTitle>
						<CardDescription>这条公告可能已经被删除。</CardDescription>
					</CardHeader>
					<CardContent>
						<BackButton />
					</CardContent>
				</Card>
			)}
		</>
	);
}

function EditCard({ item, boatTypes }: { item: AnnouncementItem; boatTypes: { code: string }[] }) {
	const queryClient = useQueryClient();
	const navigate = useNavigate();

	async function save(values: AnnouncementFormValues) {
		await api.PUT("/api/admin/announcements/{ann_id}", {
			params: { path: { ann_id: item.id } },
			body: toAnnouncementBody(values),
		});
		await queryClient.invalidateQueries({ queryKey: ["announcements"] });
		void navigate({ to: "/announcements", search: { saved: values.title.trim() }, replace: true });
	}

	return (
		<Card className="gap-4">
			<CardHeader>
				<CardTitle className="text-base">{item.title}</CardTitle>
				<CardDescription>
					发布于 {publishedText(item.published_at)}
					{item.publisher_name ? ` · ${item.publisher_name}` : ""}
				</CardDescription>
			</CardHeader>
			<CardContent className="flex flex-col gap-4">
				<AnnouncementForm
					initial={announcementFormOf(item)}
					boatTypes={boatTypes}
					submitLabel="保存"
					pendingLabel="保存中…"
					onSubmit={save}
				/>
				<div>
					<BackButton />
				</div>
			</CardContent>
		</Card>
	);
}

function BackButton() {
	return (
		<Button variant="outline" nativeButton={false} render={<Link to="/announcements" />}>
			返回列表
		</Button>
	);
}
