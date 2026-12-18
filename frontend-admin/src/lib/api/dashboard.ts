import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { components } from "@/lib/api/schema";

export type Dashboard = components["schemas"]["DashboardResponse"];
export type DashboardGroup = components["schemas"]["DashboardGroup"];
export type DashboardRow = components["schemas"]["DashboardRow"];
export type SlotBrief = components["schemas"]["SlotBrief"];

export const dashboardQuery = queryOptions({
	queryKey: ["dashboard"],
	queryFn: async () => {
		const { data } = await api.GET("/api/admin/dashboard");
		return data;
	},
});
