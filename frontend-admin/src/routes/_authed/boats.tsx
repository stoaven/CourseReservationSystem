import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/boats")({
	component: () => <PagePlaceholder title="艇型库存与艇台账" />,
});
