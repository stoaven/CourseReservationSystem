import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/hours")({
	component: () => <PagePlaceholder title="可预约时间范围" />,
});
