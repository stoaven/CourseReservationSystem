import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { ApiError, api } from "@/lib/api";
import { queryClient } from "@/lib/query-client";

export type Staff = NonNullable<Awaited<ReturnType<typeof fetchMe>>>;

async function fetchMe() {
	const { data } = await api.GET("/api/admin/me");
	return data;
}

export const meQuery = queryOptions({
	queryKey: ["me"],
	queryFn: fetchMe,
	staleTime: Infinity,
});

export function useMe() {
	return useQuery(meQuery);
}

export function useLogin() {
	return useMutation({
		mutationFn: async (body: { phone: string; password: string }) => {
			const { data } = await api.POST("/api/admin/login", { body });
			return data;
		},
		onSuccess: async () => {
			await queryClient.fetchQuery({ ...meQuery, staleTime: 0 });
		},
	});
}

export function useLogout() {
	return useMutation({
		mutationFn: async () => {
			await api.POST("/api/admin/logout");
		},
		onSuccess: () => {
			queryClient.clear();
		},
	});
}

export function errorMessage(error: unknown): string {
	if (error instanceof ApiError) return error.message;
	if (error instanceof Error) return error.message;
	return "操作失败，请稍后重试";
}
