"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  answerDoubt,
  askTeacher,
  closeDoubt,
  classLabel,
  fetchMyDoubts,
  fetchTeacherDoubts,
  replyToTeacher,
  resolveMyDoubt,
  type Doubt,
  type DoubtStatus,
  type SchoolNames,
} from "@/lib/school-api";

import { Card, Empty } from "./ui";

const input =
  "w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-sm";

const STATUS_KEYS: Record<DoubtStatus, string> = {
  waiting: "Waiting for teacher",
  replied: "Teacher replied",
  resolved: "Resolved",
};

function StatusBadge({ status, teacher }: { status: DoubtStatus; teacher?: boolean }) {
  const { t } = useTranslation();
  const label = teacher && status === "waiting" ? "Needs your answer" : STATUS_KEYS[status];
  const tone =
    status === "waiting"
      ? "bg-amber-500/10 text-amber-700"
      : status === "replied"
        ? "bg-blue-500/10 text-blue-700"
        : "bg-green-500/10 text-green-700";
  return <span className={`rounded-full px-2 py-0.5 text-xs ${tone}`}>{t(label)}</span>;
}

function Thread({
  doubt,
  teacher,
  schools,
  onChange,
}: {
  doubt: Doubt;
  teacher: boolean;
  schools?: SchoolNames;
  onChange: (next: Doubt) => void;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const act = async (action: () => Promise<Doubt>) => {
    setBusy(true);
    setError("");
    try {
      onChange(await action());
      setText("");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t("Something went wrong."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-[var(--border)] p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-[var(--muted-foreground)]">
          {doubt.subject}
          {teacher && ` · ${doubt.student_name} · ${classLabel(doubt.class, schools)}`} ·{" "}
          {new Date(doubt.created_at * 1000).toLocaleString()}
        </div>
        <StatusBadge status={doubt.status} teacher={teacher} />
      </div>
      <p className="text-sm font-medium">{doubt.question}</p>
      {doubt.tried && (
        <p className="mt-1 text-xs text-[var(--muted-foreground)]">
          {t("Already tried")}: {doubt.tried}
        </p>
      )}
      {doubt.messages.length > 0 && (
        <ul className="mt-3 space-y-2">
          {doubt.messages.map((message) => (
            <li
              key={message.at}
              className={`rounded-lg px-3 py-2 text-sm ${
                message.author === "teacher" ? "bg-[var(--muted)]" : "border border-[var(--border)]"
              }`}
            >
              <div className="mb-0.5 text-xs text-[var(--muted-foreground)]">{message.name}</div>
              <div className="whitespace-pre-wrap">{message.text}</div>
            </li>
          ))}
        </ul>
      )}
      {doubt.status !== "resolved" && (
        <div className="mt-3 space-y-2">
          <textarea
            aria-label={teacher ? t("Your answer") : t("Reply to your teacher")}
            className={input}
            rows={2}
            value={text}
            placeholder={teacher ? t("Your answer") : t("Reply to your teacher")}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || !text.trim()}
              onClick={() =>
                void act(() =>
                  teacher ? answerDoubt(doubt.id, text) : replyToTeacher(doubt.id, text),
                )
              }
              className="rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-medium text-[var(--primary-foreground)] disabled:opacity-60"
            >
              {teacher ? t("Send answer") : t("Send reply")}
            </button>
            {(teacher || doubt.status === "replied") && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void act(() => (teacher ? closeDoubt(doubt.id) : resolveMyDoubt(doubt.id)))
                }
                className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs"
              >
                {teacher ? t("Close doubt") : t("My doubt is cleared")}
              </button>
            )}
          </div>
          {error && <p className="text-xs text-red-500">{error}</p>}
        </div>
      )}
    </div>
  );
}

/** Student page: ask the subject teacher, and follow each doubt. */
export function StudentDoubts() {
  const { t } = useTranslation();
  const [doubts, setDoubts] = useState<Doubt[] | null>(null);
  const [form, setForm] = useState({ subject: "", question: "", tried: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    fetchMyDoubts()
      .then((result) => setDoubts(result.doubts))
      .catch(() => setError(t("Could not load your doubts.")));
  }, [t]);

  useEffect(() => {
    load();
  }, [load]);

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const doubt = await askTeacher(form.subject, form.question, form.tried);
      setDoubts((current) => [doubt, ...(current ?? [])]);
      setForm({ subject: form.subject, question: "", tried: "" });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t("Something went wrong."));
    } finally {
      setBusy(false);
    }
  };

  const replace = (next: Doubt) =>
    setDoubts((current) => (current ?? []).map((d) => (d.id === next.id ? next : d)));

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="text-[27px] font-semibold tracking-tight">{t("Ask my teacher")}</h1>
      <Card title={t("Still stuck after asking the tutor? Ask your teacher.")}>
        <div className="space-y-2">
          <input
            aria-label={t("Subject")}
            className={input}
            value={form.subject}
            placeholder={t("Subject")}
            onChange={(event) => setForm({ ...form, subject: event.target.value })}
          />
          <textarea
            aria-label={t("Your question")}
            className={input}
            rows={3}
            value={form.question}
            placeholder={t("Your question")}
            onChange={(event) => setForm({ ...form, question: event.target.value })}
          />
          <input
            aria-label={t("What have you tried? (optional)")}
            className={input}
            value={form.tried}
            placeholder={t("What have you tried? (optional)")}
            onChange={(event) => setForm({ ...form, tried: event.target.value })}
          />
          <button
            type="button"
            disabled={busy || !form.subject.trim() || !form.question.trim()}
            onClick={() => void submit()}
            className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] disabled:opacity-60"
          >
            {t("Send to my teacher")}
          </button>
          {error && <p className="text-xs text-red-500">{error}</p>}
        </div>
      </Card>
      {!doubts && !error && <div aria-busy="true">{t("Loading...")}</div>}
      {doubts && doubts.length === 0 && <Empty>{t("No doubts yet.")}</Empty>}
      <div className="space-y-3">
        {doubts?.map((doubt) => (
          <Thread key={doubt.id} doubt={doubt} teacher={false} onChange={replace} />
        ))}
      </div>
    </div>
  );
}

/** Teacher page: doubts from their classes, oldest waiting first. */
export function TeacherDoubts() {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<DoubtStatus | "">("waiting");
  const [data, setData] = useState<{
    doubts: Doubt[];
    counts: Record<DoubtStatus, number>;
    schools?: SchoolNames;
  } | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let live = true;
    fetchTeacherDoubts(filter)
      .then((result) => live && setData(result))
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, [filter]);

  const replace = (next: Doubt) =>
    setData((current) =>
      current
        ? { ...current, doubts: current.doubts.map((d) => (d.id === next.id ? next : d)) }
        : current,
    );

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[27px] font-semibold tracking-tight">{t("Student doubts")}</h1>
        <div className="flex gap-1 rounded-lg border border-[var(--border)] p-0.5 text-sm">
          {(["waiting", "replied", "resolved", ""] as const).map((option) => (
            <button
              key={option || "all"}
              type="button"
              onClick={() => setFilter(option)}
              className={`rounded-md px-3 py-1 ${
                filter === option
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                  : "text-[var(--muted-foreground)]"
              }`}
            >
              {option ? t(option === "waiting" ? "Needs your answer" : STATUS_KEYS[option]) : t("All")}
              {option && data ? ` (${data.counts[option]})` : ""}
            </button>
          ))}
        </div>
      </div>
      {error && <p className="text-sm text-red-500">{t("Could not load doubts.")}</p>}
      {!data && !error && <div aria-busy="true">{t("Loading...")}</div>}
      {data && data.doubts.length === 0 && <Empty>{t("Nothing here. Well done!")}</Empty>}
      <div className="space-y-3">
        {data?.doubts.map((doubt) => (
          <Thread
            key={doubt.id}
            doubt={doubt}
            teacher
            schools={data.schools}
            onChange={replace}
          />
        ))}
      </div>
    </div>
  );
}
