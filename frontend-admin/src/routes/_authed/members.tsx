import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/members")({
	component: () => <PagePlaceholder title="成员管理" />,
});
