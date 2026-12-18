import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/announcements")({
	component: () => <PagePlaceholder title="公告" />,
});
