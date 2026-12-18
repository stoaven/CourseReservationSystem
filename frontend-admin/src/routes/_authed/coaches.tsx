import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/coaches")({
	component: () => <PagePlaceholder title="教练与档期" />,
});
