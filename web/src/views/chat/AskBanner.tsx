import type { Pending as PendingAsk } from "@diablo/hub";
import { questionHeader, questionText } from "../../lib/asks";
import { ApprovalDetail } from "../ApprovalDetail";

/** The questions of this room that wait for his answer. */
export function AskBanner({ asks, onReview }: { asks: PendingAsk[]; onReview?: () => void }) {
  if (!asks.length) return null;
  return (
    <div className="ask-banner">
      <div className="ask-banner-left">
        <span className="status-pill warn">{asks.length === 1 ? "1 ask waiting" : `${asks.length} asks waiting`}</span>
        <span className="ask-banner-text">{questionText(asks[0]) || questionHeader(asks[0])}</span>
      </div>
      {onReview ? (
        <button type="button" className="button small primary" onClick={onReview}>
          Review
        </button>
      ) : null}
      <ApprovalDetail approval={asks[0].approval} />
    </div>
  );
}
