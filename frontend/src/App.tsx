import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  supportApi,
  type EscalationDetail,
  type EscalationListItem,
} from "./api";

type View = "chat" | "review";
type ChatMessage = {
  id: string;
  role: "customer" | "agent";
  content: string;
};

function App() {
  const [view, setView] = useState<View>("chat");

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="SupportGuard home">
          <span className="brand-mark" aria-hidden="true">S</span>
          <span>
            <strong>supportguard</strong>
            <small>Customer care workspace</small>
          </span>
        </a>
        <nav className="view-switch" aria-label="Workspace view">
          <button
            className={view === "chat" ? "nav-button active" : "nav-button"}
            onClick={() => setView("chat")}
            type="button"
          >
            Customer chat
          </button>
          <button
            className={view === "review" ? "nav-button active" : "nav-button"}
            onClick={() => setView("review")}
            type="button"
          >
            Reviewer panel
          </button>
        </nav>
        <span className="environment-tag"><span /> Demo workspace</span>
      </header>

      {view === "chat" ? <CustomerChat /> : <ReviewerPanel />}
    </main>
  );
}

function CustomerChat() {
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [connection, setConnection] = useState<"waking" | "ready" | "failed">("waking");
  const [verified, setVerified] = useState(false);
  const [email, setEmail] = useState("");
  const [orderNumber, setOrderNumber] = useState("");
  const [verificationMessage, setVerificationMessage] = useState("");
  const [verificationBusy, setVerificationBusy] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  const connect = useCallback(async (signal?: AbortSignal) => {
    setConnection("waking");
    try {
      let healthy = false;
      for (let attempt = 0; attempt < 8; attempt += 1) {
        try {
          await supportApi.health(signal);
          healthy = true;
          break;
        } catch (healthError) {
          if (signal?.aborted) return;
          if (attempt === 7) throw healthError;
          await new Promise((resolve) => window.setTimeout(resolve, 1800));
        }
      }
      if (!healthy || signal?.aborted) return;
      const conversation = await supportApi.createConversation();
      if (signal?.aborted) return;
      setConversationId(conversation.conversation_id);
      setConnection("ready");
      setError("");
    } catch (connectError) {
      if (!signal?.aborted) {
        setConnection("failed");
        setError(messageOf(connectError));
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void connect(controller.signal);
    return () => controller.abort();
  }, [connect]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  async function submitVerification(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (conversationId === null) return;
    setVerificationBusy(true);
    setVerificationMessage("");
    setError("");
    try {
      const result = await supportApi.verify(conversationId, email.trim(), orderNumber.trim());
      setVerified(result.verified);
      setVerificationMessage(result.message);
    } catch (verifyError) {
      setError(messageOf(verifyError));
    } finally {
      setVerificationBusy(false);
    }
  }

  async function submitMessage(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = draft.trim();
    if (!message || conversationId === null || sending) return;
    setDraft("");
    setError("");
    setMessages((current) => [
      ...current,
      { id: crypto.randomUUID(), role: "customer", content: message },
    ]);
    setSending(true);
    try {
      const result = await supportApi.chat(conversationId, message);
      if (result.needs_verification) {
        setVerified(false);
        setVerificationMessage(
          "Please complete the Verify your order form before asking about order-specific details.",
        );
      }
      setMessages((current) => [
        ...current,
        { id: crypto.randomUUID(), role: "agent", content: result.answer },
      ]);
      if (result.outcome === "escalate") {
        setMessages((current) => [
          ...current,
          {
            id: crypto.randomUUID(),
            role: "agent",
            content: "This conversation has been sent to a human reviewer.",
          },
        ]);
      }
    } catch (chatError) {
      setError(messageOf(chatError));
      setDraft(message);
    } finally {
      setSending(false);
    }
  }

  const canSend = connection === "ready" && conversationId !== null && !sending;

  return (
    <section className="workspace chat-workspace">
      <div className="workspace-heading">
        <div>
          <p className="eyebrow">CUSTOMER SUPPORT</p>
          <h1>How can we help?</h1>
          <p className="subheading">Ask about an order, a return, or an address update.</p>
        </div>
        <span className="privacy-note"><LockIcon /> Dummy data only</span>
      </div>

      {connection === "waking" && (
        <div className="status-banner waking" role="status">
          <span className="spinner" />
          <span><strong>Waking up the support server…</strong><small>It may take a few seconds on the free hosting tier.</small></span>
        </div>
      )}
      {connection === "failed" && (
        <div className="status-banner error-banner" role="alert">
          <span><strong>Could not reach the support server.</strong><small>{error || "Check the API URL and try again."}</small></span>
          <button className="button button-secondary" onClick={() => void connect()} type="button">Retry</button>
        </div>
      )}

      <div className="chat-layout">
        <aside className="verification-card">
          <div className="section-title-row">
            <span className={verified ? "step-number verified" : "step-number"}>{verified ? "✓" : "1"}</span>
            <div><h2>Verify your order</h2><p>Needed before order details or changes.</p></div>
          </div>
          <form onSubmit={submitVerification} className="form-stack">
            <label>
              Email address
              <input
                autoComplete="email"
                disabled={connection !== "ready"}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                required
                type="email"
                value={email}
              />
            </label>
            <label>
              Order number
              <input
                disabled={connection !== "ready"}
                onChange={(event) => setOrderNumber(event.target.value)}
                placeholder="SG-1001"
                required
                value={orderNumber}
              />
            </label>
            <button
              className="button button-secondary full-width"
              disabled={connection !== "ready" || verificationBusy}
              type="submit"
            >
              {verificationBusy ? "Checking…" : verified ? "Verify another order" : "Verify identity"}
            </button>
          </form>
          {verificationMessage && (
            <p className={verified ? "inline-feedback success" : "inline-feedback"} role="status">
              {verificationMessage}
            </p>
          )}
          {!verified && (
            <p className="verification-hint" role="note">
              Verify here before asking about an order. Email addresses and order numbers
              sent in chat cannot verify your identity.
            </p>
          )}
          {verified && <p className="verified-note"><span /> Identity verified for this conversation.</p>}
          <div className="privacy-callout">
            <LockIcon />
            <p>We only use your email and order number to verify access. Never share passwords or payment details here.</p>
          </div>
        </aside>

        <section className="chat-card" aria-label="Support conversation">
          <div className="chat-card-header">
            <div className="assistant-avatar">S</div>
            <div><h2>SupportGuard assistant</h2><p><span className="online-dot" /> Online</p></div>
            <span className="secure-label"><LockIcon /> Secure</span>
          </div>
          <div className="message-list" aria-live="polite">
            {messages.length === 0 && (
              <div className="empty-chat">
                <div className="empty-chat-icon"><ChatIcon /></div>
                <h3>Welcome to SupportGuard</h3>
                <p>I can help with order status, return eligibility, and eligible address updates. I’ll connect you with a person if your request needs review.</p>
                <span>Start by verifying your email and order number for order-specific help.</span>
              </div>
            )}
            {messages.map((message) => (
              <article
                className={`message ${message.role === "customer" ? "customer-message" : "agent-message"}`}
                key={message.id}
              >
                {message.role === "agent" && <span className="message-avatar">S</span>}
                <p>{message.content}</p>
              </article>
            ))}
            {sending && (
              <div className="message agent-message typing" aria-label="Assistant is typing">
                <span className="message-avatar">S</span>
                <p><i /><i /><i /></p>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
          {error && connection === "ready" && <p className="form-error chat-error" role="alert">{error}</p>}
          <form className="composer" onSubmit={submitMessage}>
            <label className="visually-hidden" htmlFor="chat-message">Your message</label>
            <textarea
              id="chat-message"
              disabled={!canSend}
              maxLength={4000}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder={connection === "ready" ? "Type your message…" : "Waiting for the support server…"}
              rows={1}
              value={draft}
            />
            <button className="send-button" disabled={!canSend || !draft.trim()} type="submit" aria-label="Send message">
              <SendIcon />
            </button>
          </form>
          <p className="composer-caption">AI responses can be imperfect. Sensitive requests are routed to a human.</p>
        </section>
      </div>
      <footer className="page-footer">SupportGuard · A customer support demo using fictional store data</footer>
    </section>
  );
}

function ReviewerPanel() {
  const [items, setItems] = useState<EscalationListItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<EscalationDetail | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [savingDecision, setSavingDecision] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [decisionReason, setDecisionReason] = useState("");
  const [editedText, setEditedText] = useState("");

  const refreshList = useCallback(async () => {
    setLoadingList(true);
    setError("");
    try {
      const nextItems = await supportApi.escalations();
      setItems(nextItems);
      setSelectedId((current) =>
        current !== null && nextItems.some((item) => item.id === current)
          ? current
          : nextItems[0]?.id ?? null,
      );
    } catch (listError) {
      setError(messageOf(listError));
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void refreshList();
  }, [refreshList]);

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      return;
    }
    let active = true;
    setLoadingDetail(true);
    setError("");
    void supportApi
      .escalation(selectedId)
      .then((nextDetail) => {
        if (active) {
          setDetail(nextDetail);
          setEditedText(nextDetail.handoff.recommended_next_step);
          setDecisionReason("");
        }
      })
      .catch((detailError: unknown) => {
        if (active) setError(messageOf(detailError));
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  async function saveDecision(decision: "approve" | "edit" | "reject") {
    if (selectedId === null || savingDecision) return;
    setSavingDecision(true);
    setError("");
    setNotice("");
    try {
      await supportApi.decide(
        selectedId,
        decision,
        decisionReason.trim() || undefined,
        decision === "edit" ? editedText.trim() : undefined,
      );
      setNotice(`Decision recorded: ${decision}.`);
      setDetail(null);
      await refreshList();
    } catch (decisionError) {
      setError(messageOf(decisionError));
    } finally {
      setSavingDecision(false);
    }
  }

  const handoff = detail?.handoff;
  const selectedSummary = useMemo(
    () => items.find((item) => item.id === selectedId),
    [items, selectedId],
  );

  return (
    <section className="workspace reviewer-workspace">
      <div className="workspace-heading">
        <div>
          <p className="eyebrow">HUMAN REVIEW</p>
          <h1>Reviewer queue</h1>
          <p className="subheading">Review escalated conversations and record a decision.</p>
        </div>
        <button className="button button-secondary" onClick={() => void refreshList()} type="button" disabled={loadingList}>
          <RefreshIcon /> Refresh queue
        </button>
      </div>

      {error && <div className="status-banner error-banner" role="alert">{error}</div>}
      {notice && <div className="status-banner success-banner" role="status">{notice}</div>}

      <div className="review-layout">
        <aside className="queue-card">
          <div className="queue-heading">
            <div><h2>Pending cases</h2><p>Awaiting reviewer decision</p></div>
            <span className="count-badge">{items.length}</span>
          </div>
          {loadingList && items.length === 0 ? (
            <p className="queue-empty">Loading cases…</p>
          ) : items.length === 0 ? (
            <div className="queue-empty">
              <span className="empty-check">✓</span>
              <strong>All caught up</strong>
              <span>No cases are waiting for review.</span>
            </div>
          ) : (
            <ul className="queue-list">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    className={selectedId === item.id ? "queue-item selected" : "queue-item"}
                    onClick={() => setSelectedId(item.id)}
                    type="button"
                  >
                    <span className="queue-item-top">
                      <strong>{formatReason(item.escalation_reason)}</strong>
                      <time>{formatDate(item.created_at)}</time>
                    </span>
                    <span className="queue-decision">{item.decision_needed}</span>
                    <span className="queue-case-id">Case #{item.id}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="case-panel" aria-label="Escalation details">
          {loadingDetail && <div className="case-loading"><span className="spinner" /> Loading case…</div>}
          {!loadingDetail && !detail && (
            <div className="case-empty">
              <div className="empty-chat-icon"><ReviewIcon /></div>
              <h2>Select a case to review</h2>
              <p>{selectedSummary ? "Loading case details…" : "Pending escalations will appear here."}</p>
            </div>
          )}
          {!loadingDetail && detail && handoff && (
            <div className="case-content">
              <div className="case-banner">
                <div className="alert-symbol">!</div>
                <div>
                  <p className="eyebrow">ESCALATED · CASE #{detail.id}</p>
                  <h2>{formatReason(detail.escalation_reason)}</h2>
                  <p>{detail.decision_needed}</p>
                </div>
              </div>

              <section className="case-section customer-status">
                <div>
                  <p className="section-label">CUSTOMER</p>
                  <strong>{handoff.customer.id === null ? "Not identified" : `Customer #${handoff.customer.id}`}</strong>
                </div>
                <span className={handoff.customer.verified ? "badge badge-verified" : "badge badge-unverified"}>
                  <span />{handoff.customer.verified ? "Verified" : "Not verified"}
                </span>
                <span className="verification-method">
                  {handoff.customer.verification_method
                    ? ` via ${handoff.customer.verification_method.replaceAll("_", " ")}`
                    : "No verification recorded"}
                </span>
              </section>

              <section className="case-section">
                <p className="section-label">ISSUE SUMMARY</p>
                <p className="issue-summary">{handoff.customer_issue}</p>
                <p className="confidence-line">Agent confidence: <strong>{Math.round(handoff.agent_confidence * 100)}%</strong></p>
              </section>

              <section className="case-section recommendation-section">
                <p className="section-label">RECOMMENDED NEXT STEP</p>
                <div className="recommendation-box">
                  <p>{handoff.recommended_next_step}</p>
                  {handoff.open_questions.length > 0 && (
                    <div className="open-questions">
                      <strong>Open questions</strong>
                      <ul>{handoff.open_questions.map((question, index) => <li key={`${index}-${question}`}>{question}</li>)}</ul>
                    </div>
                  )}
                </div>
                <label className="review-label" htmlFor="decision-reason">Reviewer note <span>Optional</span></label>
                <textarea
                  id="decision-reason"
                  className="review-textarea short"
                  maxLength={2000}
                  onChange={(event) => setDecisionReason(event.target.value)}
                  placeholder="Add context for this decision…"
                  value={decisionReason}
                />
                <label className="review-label" htmlFor="edited-next-step">Edit recommended text <span>Required for Edit</span></label>
                <textarea
                  id="edited-next-step"
                  className="review-textarea"
                  maxLength={2000}
                  onChange={(event) => setEditedText(event.target.value)}
                  value={editedText}
                />
                <div className="decision-actions">
                  <button className="button button-approve" disabled={savingDecision} onClick={() => void saveDecision("approve")} type="button">
                    <CheckIcon /> Approve
                  </button>
                  <button
                    className="button button-edit"
                    disabled={savingDecision || !editedText.trim()}
                    onClick={() => void saveDecision("edit")}
                    type="button"
                  >
                    Edit &amp; save
                  </button>
                  <button className="button button-reject" disabled={savingDecision} onClick={() => void saveDecision("reject")} type="button">
                    Reject
                  </button>
                </div>
                {savingDecision && <p className="saving-note" role="status">Saving reviewer decision…</p>}
              </section>

              <section className="case-section">
                <p className="section-label">ACTIONS TAKEN</p>
                {handoff.actions_taken.length === 0 ? (
                  <p className="muted-copy">No customer-data tools or write actions were recorded.</p>
                ) : (
                  <ol className="timeline">
                    {handoff.actions_taken.map((action, index) => (
                      <li key={`${action.tool_name}-${action.timestamp}-${index}`}>
                        <span className="timeline-dot" />
                        <div><strong>{action.summary}</strong><small>{action.tool_name.replaceAll("_", " ")} · {formatDate(action.timestamp)}</small></div>
                      </li>
                    ))}
                  </ol>
                )}
                {handoff.actions_not_taken.length > 0 && (
                  <div className="not-taken">
                    <strong>Actions not taken</strong>
                    <ul>{handoff.actions_not_taken.map((action, index) => <li key={`${index}-${action}`}>{action}</li>)}</ul>
                  </div>
                )}
              </section>

              <section className="case-section sources-section">
                <p className="section-label">APPROVED SOURCES</p>
                {handoff.sources.length === 0 ? (
                  <p className="muted-copy">No policy excerpts were retrieved for this case.</p>
                ) : (
                  handoff.sources.map((source, index) => (
                    <details className="source-item" key={`${source.document}-${source.section}-${index}`}>
                      <summary><span>{source.document.replaceAll("_", " ")}</span><strong>{source.section}</strong></summary>
                      <blockquote>{source.snippet}</blockquote>
                    </details>
                  ))
                )}
              </section>

              <details className="transcript-details">
                <summary>Full conversation transcript <span>{detail.transcript.length} messages</span></summary>
                <div className="transcript-list">
                  {detail.transcript.map((message, index) => (
                    <article className={`transcript-message transcript-${message.role}`} key={`${index}-${message.created_at}`}>
                      <span>{message.role}</span>
                      <p>{message.content}</p>
                      <time>{formatDate(message.created_at)}</time>
                    </article>
                  ))}
                </div>
              </details>
            </div>
          )}
        </section>
      </div>
      <footer className="page-footer">Reviewer decisions are saved to the SupportGuard review log.</footer>
    </section>
  );
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

function formatReason(reason: string): string {
  return reason.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function LockIcon() {
  return <svg aria-hidden="true" viewBox="0 0 16 16" className="icon"><rect x="3" y="7" width="10" height="7" rx="1.5" /><path d="M5 7V5a3 3 0 0 1 6 0v2" /></svg>;
}

function ChatIcon() {
  return <svg aria-hidden="true" viewBox="0 0 24 24" className="large-icon"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5 8 8 0 0 1-3.5-.8L4 20l1.5-4A7.5 7.5 0 1 1 20 11.5Z" /><path d="M8 11h.01M12 11h.01M16 11h.01" /></svg>;
}

function SendIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20" className="icon"><path d="m3 9 14-6-5 14-2.5-5.5L3 9Z" /><path d="M9.5 11.5 17 3" /></svg>;
}

function CheckIcon() {
  return <svg aria-hidden="true" viewBox="0 0 16 16" className="icon"><path d="m3 8 3.2 3.2L13 4.5" /></svg>;
}

function RefreshIcon() {
  return <svg aria-hidden="true" viewBox="0 0 16 16" className="icon"><path d="M13.5 7A5.5 5.5 0 0 0 4 3.4L2.5 5" /><path d="M2.5 2.5V5H5" /><path d="M2.5 9A5.5 5.5 0 0 0 12 12.6l1.5-1.6" /><path d="M13.5 13.5V11H11" /></svg>;
}

function ReviewIcon() {
  return <svg aria-hidden="true" viewBox="0 0 24 24" className="large-icon"><path d="M5 4h14v16H5z" /><path d="M8 8h8M8 12h8M8 16h5" /></svg>;
}

export default App;
