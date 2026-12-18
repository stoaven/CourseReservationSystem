import { redirect } from "@tanstack/react-router";

export const HOME_PATH = "/admin/";
export const LOGIN_PATH = "/admin/login";
const NEXT_PATTERN = /^\/admin(?=\/|\?|#|$)/;

function hasUnsafeChars(value: string): boolean {
	return Array.from(value).some((ch) => ch.charCodeAt(0) < 0x20 || ch === "\\");
}

/** Only in-app admin addresses may be used as a post-login return target. */
export function safeNext(next: unknown): string {
	if (typeof next !== "string" || !NEXT_PATTERN.test(next) || hasUnsafeChars(next)) {
		return HOME_PATH;
	}
	if (next.split(/[?#]/, 1)[0] === LOGIN_PATH) return HOME_PATH;
	return next;
}

export function loginUrl(next: unknown): string {
	const target = safeNext(next);
	return target === HOME_PATH ? LOGIN_PATH : `${LOGIN_PATH}?next=${encodeURIComponent(target)}`;
}

export function goToLogin(next: unknown): void {
	window.location.replace(loginUrl(next));
}

/** Router redirect to the login page, remembering the admin address that was refused. */
export function loginRedirect(href: string) {
	return redirect({ to: "/login", search: { next: safeNext(href) }, replace: true });
}
