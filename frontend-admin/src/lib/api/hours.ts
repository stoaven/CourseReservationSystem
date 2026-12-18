import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const hoursQuery = queryOptions({
	queryKey: ["hours"],
	queryFn: async () => {
		const { data } = await api.GET("/api/admin/hours");
		if (!data) throw new Error("没有取到时间范围数据");
		return data;
	},
});
