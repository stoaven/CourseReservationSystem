import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const announcementsQuery = queryOptions({
	queryKey: ["announcements"],
	queryFn: async () => (await api.GET("/api/admin/announcements")).data?.items ?? [],
});
