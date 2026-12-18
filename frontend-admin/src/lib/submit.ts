import { useMutation } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, isApiError } from "./api/client";

export const SUBMIT_NETWORK_ERROR_MESSAGE = "网络异常，没有保存成功，请检查网络后重试";
const GENERIC_ERROR_MESSAGE = "操作失败，请稍后重试";

export function submitErrorMessage(error: unknown): string {
	if (error instanceof ApiError && error.status !== 0) return error.message;
	if (isApiError(error) || error instanceof TypeError) return SUBMIT_NETWORK_ERROR_MESSAGE;
	return GENERIC_ERROR_MESSAGE;
}

export interface SubmitOptions<TData, TVariables> {
	mutationFn: (variables: TVariables) => Promise<TData>;
	onSuccess?: (data: TData, variables: TVariables) => void | Promise<void>;
}

/** 写操作的提交状态：`run` 不抛错，失败信息放在 `errorMessage`，并在出错时滚到 `errorRef` 所在的元素。 */
export function useSubmit<TData, TVariables>({ mutationFn, onSuccess }: SubmitOptions<TData, TVariables>) {
	const mutation = useMutation({ mutationFn, onSuccess });
	const errorRef = useRef<HTMLDivElement>(null);
	const running = useRef(false);

	useEffect(() => {
		if (mutation.error) errorRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
	}, [mutation.error]);

	const run = useCallback(
		async (variables: TVariables): Promise<TData | undefined> => {
			if (running.current) return undefined;
			running.current = true;
			try {
				return await mutation.mutateAsync(variables);
			} catch {
				return undefined;
			} finally {
				running.current = false;
			}
		},
		[mutation],
	);

	return {
		run,
		isPending: mutation.isPending,
		error: mutation.error,
		errorMessage: mutation.error ? submitErrorMessage(mutation.error) : undefined,
		reset: mutation.reset,
		errorRef,
	};
}

/** 写操作成功后的内联提示：显示 `NOTICE_DURATION_MS` 后自动消失，重复调用重新计时。 */
export const NOTICE_DURATION_MS = 4000;

export function useNotice() {
	const [notice, setNotice] = useState<string>();
	const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

	useEffect(() => () => clearTimeout(timer.current), []);

	const show = useCallback((message: string) => {
		clearTimeout(timer.current);
		setNotice(message);
		timer.current = setTimeout(() => setNotice(undefined), NOTICE_DURATION_MS);
	}, []);

	return { notice, show, clear: () => setNotice(undefined) };
}
