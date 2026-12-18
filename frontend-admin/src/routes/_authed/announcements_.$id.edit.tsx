import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/announcements_/$id/edit")({
	component: () => <PagePlaceholder title="编辑公告" />,
});
