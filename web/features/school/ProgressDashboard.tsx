"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  fetchSchoolDashboard,
  type SchoolDashboard,
  type StudentKpis,
} from "@/lib/school-api";

function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : `${value}%`;
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3">
      <div className="text-xs text-[var(--muted-foreground)]">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-[var(--foreground)]">
        {value}
      </div>
      {hint && <div className="mt-0.5 text-xs text-[var(--muted-foreground)]">{hint}</div>}
    </div>
  );
}

function Bar({ value }: { value: number }) {
  return (
    <div className="h-2 w-full rounded-full bg-[var(--muted)]">
      <div
        className="h-2 rounded-full bg-[var(--primary)]"
        style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
      />
    </div>
  );
}

function StudentCard({ kpis }: { kpis: StudentKpis }) {
  const { t } = useTranslation();
  const { home, school } = kpis;
  const focus =
    home.focus.focus_score === null ? null : Math.round(home.focus.focus_score * 100);
  const maxDaily = Math.max(1, ...Object.values(home.daily_minutes));
  return (
    <section className="space-y-4">
      <h2 className="text-[13.5px] font-medium text-[var(--foreground)]">
        {kpis.student.username}
      </h2>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Tile label={t("Learning time")} value={`${home.learning_minutes} ${t("min")}`} />
        <Tile
          label={t("Active days")}
          value={`${home.active_days}/${kpis.days}`}
          hint={`${t("Day streak")}: ${home.streak_days}`}
        />
        <Tile
          label={t("Homework done")}
          value={
            school.homework.assigned
              ? `${school.homework.done}/${school.homework.assigned}`
              : "–"
          }
        />
        <Tile label={t("Average mastery")} value={percent(home.average_mastery_percent)} />
        <Tile
          label={t("Quiz accuracy")}
          value={percent(home.quiz.accuracy_percent)}
          hint={
            home.quiz.change === null
              ? undefined
              : `${home.quiz.change >= 0 ? "+" : ""}${home.quiz.change}%`
          }
        />
        <Tile label={t("Focus score")} value={percent(focus)} />
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
          <h3 className="mb-3 text-sm font-medium">{t("Learning time")}</h3>
          <div className="flex h-24 items-end gap-1">
            {Object.entries(home.daily_minutes).map(([day, minutes]) => (
              <div
                key={day}
                title={`${day}: ${minutes} ${t("min")}`}
                className="flex-1 rounded-t bg-[var(--primary)] opacity-80"
                style={{ height: `${(100 * minutes) / maxDaily}%`, minHeight: 2 }}
              />
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
          <h3 className="mb-3 text-sm font-medium">{t("Upcoming tests")}</h3>
          {school.tests.length === 0 ? (
            <p className="text-sm text-[var(--muted-foreground)]">–</p>
          ) : (
            <ul className="space-y-2">
              {school.tests.map((test) => (
                <li key={`${test.subject}-${test.date}`} className="text-sm">
                  <div className="flex justify-between gap-2">
                    <span>
                      {test.subject} · {test.name}
                    </span>
                    <span className="text-[var(--muted-foreground)]">{test.date}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-2">
                    <Bar value={test.readiness_percent ?? 0} />
                    <span className="w-28 text-right text-xs text-[var(--muted-foreground)]">
                      {test.practised
                        ? `${t("Readiness")} ${percent(test.readiness_percent)}`
                        : t("Not practised yet")}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
        <h3 className="mb-3 text-sm font-medium">{t("Subjects")}</h3>
        {home.subjects.length === 0 ? (
          <p className="text-sm text-[var(--muted-foreground)]">–</p>
        ) : (
          <ul className="space-y-2">
            {home.subjects.map((subject) => (
              <li key={subject.name} className="flex items-center gap-3 text-sm">
                <span className="w-48 truncate">{subject.name}</span>
                <Bar value={subject.mastery_percent} />
                <span className="w-24 text-right text-xs text-[var(--muted-foreground)]">
                  {subject.mastered_points}/{subject.total_points} · {subject.mastery_percent}%
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {!school.connected && (
        <p className="text-xs text-[var(--muted-foreground)]">
          {t("School data not connected yet.")}
        </p>
      )}
    </section>
  );
}

export default function ProgressDashboard() {
  const { t } = useTranslation();
  const [days, setDays] = useState<7 | 30>(7);
  const [data, setData] = useState<SchoolDashboard | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let live = true;
    fetchSchoolDashboard(days)
      .then((result) => {
        if (!live) return;
        setError(false);
        setData(result);
      })
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, [days]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[27px] font-semibold tracking-tight">{t("School progress")}</h1>
        <div className="flex gap-1 rounded-lg border border-[var(--border)] p-0.5 text-sm">
          {([7, 30] as const).map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => setDays(option)}
              className={`rounded-md px-3 py-1 ${
                days === option
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                  : "text-[var(--muted-foreground)]"
              }`}
            >
              {option === 7 ? t("Last 7 days") : t("Last 30 days")}
            </button>
          ))}
        </div>
      </div>
      {error && <p className="text-sm text-red-500">{t("Retry")}</p>}
      {!error && !data && <div aria-busy="true">{t("Loading...")}</div>}
      {data && data.students.length === 0 && (
        <p className="text-sm text-[var(--muted-foreground)]">{t("No linked students yet.")}</p>
      )}
      {data?.students.map((kpis) => <StudentCard key={kpis.student.id} kpis={kpis} />)}
    </div>
  );
}
