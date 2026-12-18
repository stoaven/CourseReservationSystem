import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/_authed/attendance")({
	component: () => <PagePlaceholder title="考勤报表" />,
});
