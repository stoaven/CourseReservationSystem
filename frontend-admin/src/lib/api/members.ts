import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const membersQuery = (q: string) =>
	queryOptions({
		queryKey: ["members", q],
		queryFn: async () =>
			(await api.GET("/api/admin/members", { params: { query: { q: q || null } } })).data?.items ?? [],
	});

/** 每次调用都会写一条审计记录：只在打开编辑弹窗时请求。 */
export const memberDetailQuery = (id: number) =>
	queryOptions({
		queryKey: ["members", "detail", id],
		staleTime: 0,
		gcTime: 0,
		queryFn: async () => {
			const { data } = await api.GET("/api/admin/members/{member_id}", { params: { path: { member_id: id } } });
			if (!data) throw new Error("成员不存在");
			return data.member;
		},
	});
