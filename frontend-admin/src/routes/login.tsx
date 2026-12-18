import { createFileRoute } from "@tanstack/react-router";
import { PagePlaceholder } from "@/components/page-placeholder";

export const Route = createFileRoute("/login")({
	component: () => <PagePlaceholder title="管理后台登录" />,
});
