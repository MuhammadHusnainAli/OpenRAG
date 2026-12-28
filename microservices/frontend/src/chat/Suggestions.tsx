import { ArrowUpRight } from "lucide-react";

/** The agent owner's suggested questions, on an empty chat. One click asks it. */
export function Suggestions({ questions, onAsk }: { questions?: string[]; onAsk: (question: string) => void }) {
  if (!questions?.length) return null;
  return (
    <ul className="suggestions" aria-label="Suggested questions">
      {questions.map((q) => (
        <li key={q}>
          <button type="button" className="suggestion" onClick={() => onAsk(q)}>
            <span>{q}</span><ArrowUpRight aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}
