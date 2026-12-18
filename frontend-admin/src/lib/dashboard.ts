export interface SlotGroupLike {
	slot: { id: number };
	active_count: number;
	cancelled_count: number;
}

/** 全部预约都已取消的时段默认隐藏，勾选后才显示。 */
export function visibleGroups<T extends SlotGroupLike>(groups: T[], showCancelled: boolean): T[] {
	if (showCancelled) return groups;
	return groups.filter((g) => g.active_count > 0);
}

export function homeEmptyText({
	slotCount,
	groupCount,
	visibleCount,
}: {
	slotCount: number;
	groupCount: number;
	visibleCount: number;
}): string | undefined {
	if (visibleCount > 0) return undefined;
	if (groupCount === 0) return slotCount === 0 ? "今日暂无课次" : "今日暂无约课";
	return "今日的预约都已取消";
}
