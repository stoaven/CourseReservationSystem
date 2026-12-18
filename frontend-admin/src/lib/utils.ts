import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
	return twMerge(clsx(inputs));
}

const WEEKDAY_CHARS = ["日", "一", "二", "三", "四", "五", "六"];

export function dateWithWeekday(date: string): string {
	const day = new Date(`${date}T00:00:00`);
	return Number.isNaN(day.getTime()) ? date : `${date} 周${WEEKDAY_CHARS[day.getDay()]}`;
}
