import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";

export function coachesQuery(start: string, end: string) {
	return queryOptions({
		queryKey: ["coaches", start, end],
		queryFn: async () => {
			const { data } = await api.GET("/api/admin/coaches", { params: { query: { start, end } } });
			if (!data) throw new Error("没有取到教练档期数据");
			return data;
		},
	});
}
