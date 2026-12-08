"use client";

import { useTranslation } from "react-i18next";

import type { Leaderboard } from "@/lib/school-api";

import { Empty } from "./ui";

/** This week's class leaderboard: first names, points, and the student's own rank. */
export default function LeaderboardList({ board }: { board: Leaderboard }) {
  const { t } = useTranslation();
  if (!board.enabled) return <Empty>{t("Your teacher has turned the leaderboard off.")}</Empty>;
  if (!board.entries.length) return <Empty>{t("No points yet this week.")}</Empty>;
  const meShown = board.entries.some((entry) => entry.is_me);
  return (
    <div className="space-y-2">
      <ol className="space-y-1">
        {board.entries.map((entry) => (
          <li
            key={`${entry.rank}-${entry.name}`}
            className={`flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm ${
              entry.is_me ? "bg-[var(--muted)] font-medium" : ""
            }`}
          >
            <span className="w-6 text-right tabular-nums text-[var(--muted-foreground)]">
              {entry.rank}
            </span>
            <span className="flex-1 truncate">
              {entry.name}
              {entry.is_me ? ` (${t("you")})` : ""}
            </span>
            <span className="tabular-nums">{entry.points}</span>
          </li>
        ))}
      </ol>
      {!meShown && board.me && (
        <p className="border-t border-[var(--border)] pt-2 text-sm">
          {t("Your rank")}: {board.me.rank} · {board.me.points} {t("points")}
        </p>
      )}
      <p className="text-xs text-[var(--muted-foreground)]">
        {t("Points for questions, practice and active days. Resets every Monday.")}
      </p>
    </div>
  );
}
