import { redirect } from "@tanstack/react-router";

export const HOME_PATH = "/admin/";
export const LOGIN_PATH = "/admin/login";
export const FORBIDDEN_PATH = "/admin/forbidden";
const NO_RETURN_PATHS = new Set([LOGIN_PATH, FORBIDDEN_PATH]);
const NEXT_PATTERN = /^\/admin(?=\/|\?|#|$)/;

function hasUnsafeChars(value: string): boolean {
	return Array.from(value).some((ch) => ch.charCodeAt(0) < 0x20 || ch === "\\");
}

/** Only in-app admin addresses may be used as a post-login return target. */
export function safeNext(next: unknown): string {
	if (typeof next !== "string" || !NEXT_PATTERN.test(next) || hasUnsafeChars(next)) {
		return HOME_PATH;
	}
	if (NO_RETURN_PATHS.has(next.split(/[?#]/, 1)[0])) return HOME_PATH;
	return next;
}

export function loginUrl(next: unknown): string {
	const target = safeNext(next);
	return target === HOME_PATH ? LOGIN_PATH : `${LOGIN_PATH}?next=${encodeURIComponent(target)}`;
}

export function goToLogin(next: unknown): void {
	window.location.replace(loginUrl(next));
}

/** 403 落到无权限页：整页跳转，顺带清掉内存里的队列与缓存。 */
export function goToForbidden(): void {
	if (typeof window === "undefined" || window.location.pathname === FORBIDDEN_PATH) return;
	window.location.replace(FORBIDDEN_PATH);
}

/** Router redirect to the login page, remembering the admin address that was refused. */
export function loginRedirect(href: string) {
	return redirect({ to: "/login", search: { next: safeNext(href) }, replace: true });
}
