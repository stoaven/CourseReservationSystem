import { queryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const boatTypesQuery = queryOptions({
	queryKey: ["boat-types"],
	queryFn: async () => (await api.GET("/api/admin/boat-types")).data?.items ?? [],
});

export const boatsQuery = queryOptions({
	queryKey: ["boats"],
	queryFn: async () => (await api.GET("/api/admin/boats")).data?.items ?? [],
});

export const unavailableQuery = queryOptions({
	queryKey: ["boats", "unavailable"],
	queryFn: async () => (await api.GET("/api/admin/boats/unavailable")).data?.items ?? [],
});
