"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { classLabel, fetchLeaderboard, type Leaderboard } from "@/lib/school-api";

import LeaderboardList from "./LeaderboardList";
import { Card } from "./ui";

export default function ClassLeaderboard() {
  const { t } = useTranslation();
  const [board, setBoard] = useState<Leaderboard | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let live = true;
    fetchLeaderboard()
      .then((result) => live && setBoard(result))
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <h1 className="text-[27px] font-semibold tracking-tight">{t("Class leaderboard")}</h1>
      {error && <p className="text-sm text-red-500">{t("Could not load the leaderboard.")}</p>}
      {!error && !board && <div aria-busy="true">{t("Loading...")}</div>}
      {board && (
        <Card title={`${t("Class")} ${classLabel(board.class)} · ${t("This week")}`}>
          <LeaderboardList board={board} />
        </Card>
      )}
    </div>
  );
}
