"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { answerQuestion, type StudentQuestion } from "@/lib/school-api";

const LEVEL_KEYS: Record<StudentQuestion["level"], string> = {
  easy: "Easy",
  medium: "Medium",
  hard: "Hard",
};

/** One multiple-choice question; the first answer counts and shows the key. */
export default function QuestionCard({
  question,
  index,
  onAnswered,
}: {
  question: StudentQuestion;
  index: number;
  onAnswered?: (question: StudentQuestion) => void;
}) {
  const { t } = useTranslation();
  const [state, setState] = useState(question);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const choose = async (choice: number) => {
    if (state.answered || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await answerQuestion(state.id, choice);
      setState(result);
      onAnswered?.(result);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t("Something went wrong."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-[var(--border)] p-4">
      <div className="mb-2 flex items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
        <span>
          {t("Question")} {index + 1}
        </span>
        <span className="rounded-full border border-[var(--border)] px-2 py-0.5">
          {t(LEVEL_KEYS[state.level])}
        </span>
      </div>
      <p className="mb-3 text-sm font-medium">{state.question}</p>
      <ul className="space-y-1.5">
        {state.options.map((option, choice) => {
          const isKey = state.answered && choice === state.answer_index;
          const isWrongPick = state.answered && choice === state.chosen && !state.correct;
          return (
            <li key={`${state.id}-${choice}`}>
              <button
                type="button"
                disabled={state.answered || busy}
                onClick={() => void choose(choice)}
                className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
                  isKey
                    ? "border-green-500 bg-green-500/10"
                    : isWrongPick
                      ? "border-red-500 bg-red-500/10"
                      : "border-[var(--border)] hover:bg-[var(--muted)]"
                }`}
              >
                {option}
              </button>
            </li>
          );
        })}
      </ul>
      {state.answered && (
        <p className="mt-3 text-sm">
          <span className={state.correct ? "text-green-600" : "text-red-500"}>
            {state.correct ? t("Correct!") : t("Not quite.")}
          </span>{" "}
          {state.explanation}
        </p>
      )}
      {error && <p className="mt-2 text-xs text-red-500">{error}</p>}
    </div>
  );
}
