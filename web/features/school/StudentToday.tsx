"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { classLabel, fetchStudentHome, type StudentHome } from "@/lib/school-api";

import LeaderboardList from "./LeaderboardList";
import { Bar, Card, Empty, Tile, percent } from "./ui";

function Limits({ home }: { home: StudentHome }) {
  const { t } = useTranslation();
  const usage = home.usage_today;
  const rows = [
    usage.minutes_limit
      ? {
          label: t("Tutor time today"),
          used: usage.minutes_used,
          limit: usage.minutes_limit,
          unit: t("min"),
        }
      : null,
    usage.questions_limit
      ? {
          label: t("Questions today"),
          used: usage.questions_used,
          limit: usage.questions_limit,
          unit: "",
        }
      : null,
  ].filter((row): row is NonNullable<typeof row> => row !== null);
  if (!rows.length) return null;
  return (
    <Card title={t("Today's limits")}>
      <ul className="space-y-3">
        {rows.map((row) => (
          <li key={row.label} className="text-sm">
            <div className="mb-1 flex justify-between gap-2">
              <span>{row.label}</span>
              <span className="tabular-nums text-[var(--muted-foreground)]">
                {Math.min(row.used, row.limit)}/{row.limit} {row.unit}
              </span>
            </div>
            <Bar value={(100 * row.used) / row.limit} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function TodayCard({ home }: { home: StudentHome }) {
  const { t } = useTranslation();
  const { today } = home;
  return (
    <Card title={t("Today at school")}>
      {!today.school_connected ? (
        <Empty>{t("School data not connected yet.")}</Empty>
      ) : (
        <div className="space-y-4">
          <div>
            <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-[var(--muted-foreground)]">
              {t("Classes")}
            </h3>
            {today.timetable.length === 0 ? (
              <Empty>{t("No classes today.")}</Empty>
            ) : (
              <ul className="space-y-1 text-sm">
                {today.timetable.map((period, index) => (
                  <li key={`${period.time ?? period.period ?? index}-${period.subject}`} className="flex gap-3">
                    <span className="w-20 shrink-0 tabular-nums text-[var(--muted-foreground)]">
                      {period.time ?? period.period ?? ""}
                    </span>
                    <span>
                      {period.subject}
                      {period.topic ? ` · ${period.topic}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-[var(--muted-foreground)]">
              {t("Homework due")}
            </h3>
            {today.homework_pending.length === 0 ? (
              <Empty>{t("All homework done. Well done!")}</Empty>
            ) : (
              <ul className="space-y-1 text-sm">
                {today.homework_pending.map((item) => (
                  <li key={`${item.subject}-${item.task}`} className="flex justify-between gap-3">
                    <span>
                      {item.subject} · {item.task}
                    </span>
                    <span className="shrink-0 text-[var(--muted-foreground)]">{item.due}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

function NextTest({ home }: { home: StudentHome }) {
  const { t } = useTranslation();
  const test = home.today.next_test;
  return (
    <Card title={t("Next test")}>
      {!test ? (
        <Empty>{t("No tests coming up.")}</Empty>
      ) : (
        <div className="space-y-2 text-sm">
          <div className="flex justify-between gap-2">
            <span className="font-medium">
              {test.subject} · {test.name}
            </span>
            <span className="text-[var(--muted-foreground)]">
              {test.days_left === 0
                ? t("Today")
                : test.days_left === 1
                  ? t("Tomorrow")
                  : t("In {{count}} days", { count: test.days_left ?? 0 })}
            </span>
          </div>
          <Bar value={test.readiness_percent ?? 0} />
          <p className="text-xs text-[var(--muted-foreground)]">
            {test.practised
              ? `${t("Readiness")} ${percent(test.readiness_percent)}`
              : t("Not practised yet")}
          </p>
          <Link
            href="/chat"
            className="inline-block rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-medium text-[var(--primary-foreground)]"
          >
            {t("Revise with the tutor")}
          </Link>
        </div>
      )}
    </Card>
  );
}

function ContinueCard({ home }: { home: StudentHome }) {
  const { t } = useTranslation();
  const { learning_path: path, chat } = home.continue;
  return (
    <Card title={t("Pick up where you left off")}>
      {!path && !chat ? (
        <Empty>{t("Ask the tutor your first question to get started.")}</Empty>
      ) : (
        <ul className="space-y-2 text-sm">
          {path && (
            <li>
              <Link href="/learning" className="flex items-center gap-3 hover:underline">
                <span className="flex-1 truncate">{path.name}</span>
                <span className="w-24">
                  <Bar value={path.mastery_percent} />
                </span>
                <span className="w-10 text-right text-xs text-[var(--muted-foreground)]">
                  {path.mastery_percent}%
                </span>
              </Link>
            </li>
          )}
          {chat && (
            <li>
              <Link href={`/chat/${encodeURIComponent(chat.id)}`} className="hover:underline">
                {chat.title}
              </Link>
            </li>
          )}
        </ul>
      )}
    </Card>
  );
}

function Rewards({ home }: { home: StudentHome }) {
  const { t } = useTranslation();
  const { rewards } = home;
  return (
    <Card title={t("Coins and badges")}>
      <p className="text-sm">
        <span className="text-2xl font-semibold tabular-nums">{rewards.coins}</span>{" "}
        {t("coins")} · {rewards.points_this_week} {t("this week")}
      </p>
      {rewards.badges.length ? (
        <ul className="mt-3 flex flex-wrap gap-2">
          {rewards.badges.map((badge) => (
            <li
              key={badge.id}
              className="rounded-full border border-[var(--border)] px-2.5 py-1 text-xs"
            >
              {t(badge.name)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-[var(--muted-foreground)]">
          {t("Keep a 3-day streak to earn your first badge.")}
        </p>
      )}
    </Card>
  );
}

export default function StudentToday() {
  const { t } = useTranslation();
  const [home, setHome] = useState<StudentHome | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let live = true;
    fetchStudentHome()
      .then((result) => live && setHome(result))
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, []);

  if (error) return <p className="text-sm text-red-500">{t("Could not load your day.")}</p>;
  if (!home) return <div aria-busy="true">{t("Loading...")}</div>;
  const { stats } = home;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[27px] font-semibold tracking-tight">
            {t("Hello, {{name}}!", { name: home.name })}
          </h1>
          <p className="text-sm text-[var(--muted-foreground)]">
            {classLabel(home.class)} · {home.date}
          </p>
        </div>
        <Link
          href="/chat"
          className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)]"
        >
          {t("Ask the tutor")}
        </Link>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Tile label={t("Day streak")} value={`${stats.streak_days}`} />
        <Tile label={t("Minutes today")} value={`${stats.minutes_today}`} />
        <Tile
          label={t("Practice accuracy")}
          value={percent(stats.practice_accuracy_percent)}
          hint={`${stats.practice_answered} ${t("answered")}`}
        />
        <Tile label={t("Homework done")} value={percent(stats.homework_percent)} />
        <Tile label={t("Test readiness")} value={percent(stats.test_readiness_percent)} />
        <Tile label={t("Average mastery")} value={percent(stats.average_mastery_percent)} />
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
        <div className="space-y-3 lg:col-span-2">
          <TodayCard home={home} />
          <div className="grid gap-3 md:grid-cols-2">
            <NextTest home={home} />
            <ContinueCard home={home} />
          </div>
        </div>
        <div className="space-y-3">
          <Limits home={home} />
          <Rewards home={home} />
          <Card
            title={t("Ask my teacher")}
            action={
              <Link href="/ask-teacher" className="text-xs text-[var(--primary)] hover:underline">
                {t("Open")}
              </Link>
            }
          >
            <p className="text-sm">
              {home.doubts && home.doubts.replied > 0
                ? t("Your teacher replied to {{count}} doubt(s).", { count: home.doubts.replied })
                : home.doubts && home.doubts.waiting > 0
                  ? t("{{count}} doubt(s) waiting for your teacher.", { count: home.doubts.waiting })
                  : t("Stuck after asking the tutor? Ask your teacher.")}
            </p>
          </Card>
          <Card
            title={t("Class leaderboard")}
            action={
              <Link href="/today/leaderboard" className="text-xs text-[var(--primary)] hover:underline">
                {t("See all")}
              </Link>
            }
          >
            <LeaderboardList board={{ ...home.leaderboard, entries: home.leaderboard.entries.slice(0, 5) }} />
          </Card>
        </div>
      </div>
    </div>
  );
}
