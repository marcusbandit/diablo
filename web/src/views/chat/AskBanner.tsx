import type { Pending as PendingAsk } from "@diablo/hub";
import { Fragment } from "react";
import { questionHeader, questionText, typedFirst } from "../../lib/asks";
import { ApprovalDetail } from "../../ui/ApprovalDetail";

/** The questions of this room that wait for his answer, the ones a typed line may answer first, each with what a yes covers. */
export function AskBanner({ asks, onReview }: { asks: PendingAsk[]; onReview?: () => void }) {
  if (!asks.length) return null;
  const [first, ...rest] = typedFirst(asks);
  const more = rest.filter((q) => q.approval);
  return (
    <div className="ask-banner">
      <div className="ask-banner-left">
        <span className="status-pill warn">{asks.length === 1 ? "1 ask waiting" : `${asks.length} asks waiting`}</span>
        <span className="ask-banner-text">{questionText(first) || questionHeader(first)}</span>
      </div>
      {onReview ? (
        <button type="button" className="button small primary" onClick={onReview}>
          Review
        </button>
      ) : null}
      {first.approval || more.length ? (
        <div className="ask-banner-covers">
          <ApprovalDetail approval={first.approval} />
          {more.map((q) => (
            <Fragment key={q.id}>
              <b>{questionText(q)}</b>
              <ApprovalDetail approval={q.approval} />
            </Fragment>
          ))}
        </div>
      ) : null}
    </div>
  );
}
