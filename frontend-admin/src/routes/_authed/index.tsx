import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/")({
	component: () => <PagePlaceholder title="首页" />,
});
