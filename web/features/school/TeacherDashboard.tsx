"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  classLabel,
  fetchClasses,
  fetchClassView,
  setClassLeaderboard,
  type ClassSummary,
  type ClassView,
  type SchoolNames,
} from "@/lib/school-api";

import { Card, Empty, Tile, percent } from "./ui";

function ClassTable({ view }: { view: ClassView }) {
  const { t } = useTranslation();
  if (!view.students.length) return <Empty>{t("No students in this class yet.")}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[860px] text-sm">
        <thead className="text-left text-xs text-[var(--muted-foreground)]">
          <tr>
            <th className="py-2 pr-3 font-medium">{t("Student")}</th>
            <th className="py-2 pr-3 font-medium">{t("Minutes")}</th>
            <th className="py-2 pr-3 font-medium">{t("Active days")}</th>
            <th className="py-2 pr-3 font-medium">{t("Questions")}</th>
            <th className="py-2 pr-3 font-medium">{t("Practice accuracy")}</th>
            <th className="py-2 pr-3 font-medium">{t("Average mastery")}</th>
            <th className="py-2 pr-3 font-medium">{t("Weakest subject")}</th>
            <th className="py-2 pr-3 font-medium">{t("Homework done")}</th>
            <th className="py-2 pr-3 font-medium">{t("Focus score")}</th>
            <th className="py-2 pr-3 font-medium">{t("Needs attention")}</th>
          </tr>
        </thead>
        <tbody>
          {view.students.map((row) => (
            <tr key={row.id} className="border-t border-[var(--border)] align-top">
              <td className="py-2 pr-3">
                <div className="font-medium">{row.name}</div>
                <div className="text-xs text-[var(--muted-foreground)]">{row.email}</div>
              </td>
              <td className="py-2 pr-3 tabular-nums">{row.learning_minutes}</td>
              <td className="py-2 pr-3 tabular-nums">
                {row.active_days}/{view.days}
              </td>
              <td className="py-2 pr-3 tabular-nums">{row.questions}</td>
              <td className="py-2 pr-3 tabular-nums">{percent(row.quiz_accuracy_percent)}</td>
              <td className="py-2 pr-3 tabular-nums">{percent(row.average_mastery_percent)}</td>
              <td className="py-2 pr-3">{row.weakest_subject ?? "–"}</td>
              <td className="py-2 pr-3 tabular-nums">{percent(row.homework_percent)}</td>
              <td className="py-2 pr-3 tabular-nums">{percent(row.focus_percent)}</td>
              <td className="py-2 pr-3">
                {row.needs_attention.length ? (
                  <ul className="space-y-0.5 text-xs text-amber-600">
                    {row.needs_attention.map((reason) => (
                      <li key={reason}>{t(reason)}</li>
                    ))}
                  </ul>
                ) : (
                  <span className="text-xs text-[var(--muted-foreground)]">{t("On track")}</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function TeacherDashboard() {
  const { t } = useTranslation();
  const [classes, setClasses] = useState<ClassSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [days, setDays] = useState<7 | 30>(7);
  const [view, setView] = useState<ClassView | null>(null);
  const [error, setError] = useState(false);
  const [schools, setSchools] = useState<SchoolNames | undefined>();

  useEffect(() => {
    let live = true;
    fetchClasses()
      .then((result) => {
        if (!live) return;
        setClasses(result.classes);
        setSchools(result.schools);
        setSelected((current) => current ?? result.classes[0]?.class ?? null);
      })
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!selected) return;
    let live = true;
    fetchClassView(selected, days)
      .then((result) => {
        if (!live) return;
        setError(false);
        setView(result);
      })
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, [selected, days]);

  const toggleLeaderboard = async () => {
    if (!view) return;
    const next = !view.leaderboard_enabled;
    try {
      await setClassLeaderboard(view.class, next);
      setView({ ...view, leaderboard_enabled: next });
    } catch {
      setError(true);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[27px] font-semibold tracking-tight">{t("My classes")}</h1>
        <div className="flex flex-wrap items-center gap-2">
          {classes && classes.length > 0 && (
            <select
              aria-label={t("Class")}
              value={selected ?? ""}
              onChange={(event) => setSelected(event.target.value)}
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-sm"
            >
              {classes.map((item) => (
                <option key={item.class} value={item.class}>
                  {classLabel(item.class, schools)} ({item.students})
                </option>
              ))}
            </select>
          )}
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
      </div>

      {error && <p className="text-sm text-red-500">{t("Could not load the class.")}</p>}
      {classes && classes.length === 0 && <Empty>{t("No classes yet.")}</Empty>}
      {!error && classes === null && <div aria-busy="true">{t("Loading...")}</div>}

      {view && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
            <Tile
              label={t("Active students")}
              value={`${view.active_students}/${view.students.length}`}
            />
            <Tile label={t("Needs attention")} value={`${view.needs_attention}`} />
            <Tile
              label={t("Average minutes")}
              value={view.averages.learning_minutes === null ? "–" : `${view.averages.learning_minutes}`}
            />
            <Tile label={t("Practice accuracy")} value={percent(view.averages.quiz_accuracy_percent)} />
            <Tile label={t("Average mastery")} value={percent(view.averages.average_mastery_percent)} />
            <Tile label={t("Homework done")} value={percent(view.averages.homework_percent)} />
          </div>
          <Card
            title={`${t("Class")} ${classLabel(view.class, schools)}`}
            action={
              <label className="flex items-center gap-2 text-xs text-[var(--muted-foreground)]">
                <input
                  type="checkbox"
                  checked={view.leaderboard_enabled}
                  onChange={() => void toggleLeaderboard()}
                />
                {t("Show the class leaderboard to students")}
              </label>
            }
          >
            <ClassTable view={view} />
          </Card>
        </>
      )}
    </div>
  );
}
