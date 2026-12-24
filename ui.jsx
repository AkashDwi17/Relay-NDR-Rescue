import React, { useState as state, useEffect as effect } from "react";
import { createRoot } from "react-dom/client";
import {
  Truck,
  Send,
  MessagesSquare,
  CircleCheck,
  Timer,
  Headphones,
  Search,
  ExternalLink,
  ArrowUpRight,
  History,
  PackageCheck,
  CheckCheck,
  UserRound,
  Radio,
} from "lucide-react";
const languages = {
  en: "English",
  hi: "हिन्दी",
  ta: "தமிழ்",
  hinglish: "Hinglish",
};
const englishNames = {
  en: "English",
  hi: "Hindi",
  ta: "Tamil",
  hinglish: "Hinglish",
};
const prompts = {
  en: "Type a message",
  hi: "संदेश लिखें",
  ta: "செய்தியை எழுதுங்கள்",
  hinglish: "Message likhein",
};
const reviewRole = new URLSearchParams(location.search).get("review");
const reviewing = ["judge","operations","admin"].includes(reviewRole);
const reviewAdmin = reviewing && reviewRole === "admin";
const previewRole = new URLSearchParams(location.search).get("demo");
const preview = !reviewing && ["judge", "operations", "admin"].includes(previewRole);
const ticket = /^[A-Za-z0-9_-]+$/.test(location.hash.slice(1))
  ? location.hash.slice(1)
  : "";
const chatLink = (id) => (reviewing ? "/?review=operations#" : preview ? "/?demo=operations#" : "/#") + id;
const reasons = {
  CUSTOMER_NOT_REACHABLE: "Unreachable",
  CUSTOMER_REFUSED: "Refused",
  ADDRESS_ISSUE: "Address issue",
  COD_NOT_READY: "Cash unavailable",
  FUTURE_DELIVERY_REQUESTED: "Later delivery",
};
const time = (t) =>
  new Date(t * 1000).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
  });
async function api(path, text) {
  if (reviewing)
    path = "review/" + (path === "judge/replay" ? path : reviewRole + "/" + path);
  else if (preview)
    path = "preview/" + (path === "cases" ? previewRole + "/cases" : path);
  const res = await fetch("/api/" + path, {
    headers: {
      "X-Relay": "desk",
      "Content-Type": "application/json",
    },
    ...(text
      ? {
          method: "POST",
          body: JSON.stringify(typeof text === "string" ? { text } : text),
        }
      : {}),
  });
  let data = await res.json();
  if (!res.ok) throw Error(data.detail || "Request failed");
  return data;
}
function Bubble({ c, customer }) {
  const ref = React.useRef();
  effect(() => {
    ref.current.scrollTop = ref.current.scrollHeight;
  }, [c.id, c.messages.length]);
  return (
    <div className="thread" ref={ref}>
      {c.messages.map((m, i) => (
        <div
          key={i}
          className={
            "bubble " + ((m.role === "Customer") === customer ? "mine" : "")
          }
        >
          <b>{m.role}</b>
          {m.text}
          <small>
            {time(m.time)} <CheckCheck size={13} />
          </small>
        </div>
      ))}
    </div>
  );
}
sessionStorage.removeItem("desk");
const roles = { admin: "Admin", operations: "Operations", judge: "Judge" };
const hints = {
  admin: "Monitor recovery, brand policies and failed TMS updates.",
  operations:
    "Work the shipment queue, reply to customers and verify deliveries.",
  judge: "Try the agent with fictional shipments. No real orders will change.",
};
function Rate({ value, total }) {
  return total ? ((100 * value) / total).toFixed(2) + "%" : "—";
}
function Admin({ data, open }) {
  const o = data.overview,
    total = data.rows.length;
  const group = Object.entries(o.reasons).sort((a, b) => b[1] - a[1]);
  const exceptions = data.rows.filter((r) =>
    ["Review", "Syncing"].includes(r.state),
  );
  const brands = Object.create(null);
  data.rows.forEach((r) => {
    let b = (brands[r.brand] ??= { n: 0, done: 0, human: 0 });
    b.n++;
    if (r.state === "Resolved") b.done++;
    if (r.state === "Human") b.human++;
  });
  return (
    <div className="overview">
      <div className="board">
        <h3>Failure reasons</h3>
        {group.map(([key, n]) => (
          <div key={key} className="meter">
            <div>
              {reasons[key] || key}
              <b>{n}</b>
            </div>
            <progress max={total} value={n} />
          </div>
        ))}
        {!group.length && <p>Waiting for the first NDR.</p>}
      </div>
      <div className="board">
        <h3>Rollout targets</h3>
        <div className="stat">
          Verified reattempt success
          <b>
            <Rate value={o.successful} total={o.completed} />
          </b>
        </div>
        <p>
          {o.successful} delivered of {o.completed} verified retries · target
          above 70%
        </p>
        <div className="stat">
          Cost per rescue<b>{data.cost == null ? "—" : "₹" + data.cost}</b>
        </div>
        <p>Target ₹10 or less. Requires spend and verified deliveries.</p>
        <div className="stat">
          Confirmed returns<b>{o.actions.rto || 0}</b>
        </div>
        <p>
          Courier results recorded · {data.delivered} delivered, {data.returned}{" "}
          returned. Return share among verified results ·{" "}
          <Rate value={data.returned} total={data.returned + data.delivered} />.{" "}
          Final RTO rate needs courier data across the full shipment cohort.
          Target below 24%.
        </p>
      </div>
      <div className="board">
        <h3>TMS health</h3>
        <div className="stat">
          {o.tms}
          <b>{o.feed.status}</b>
        </div>
        <p>
          {reviewAdmin ? total + " assigned shipments" : o.feed.pages + " pages in latest poll"} · {exceptions.length} unverified
          writes
        </p>
        <div className="stat">
          Voice fallback<b>{o.voice_mode}</b>
        </div>
        {Object.entries(o.voice_counts || {}).map(([label, n]) => (
          <p key={label}>
            Voice · {label} · {n}
          </p>
        ))}
        <div className="stat">
          Human handoffs<b>{o.states.Human || 0}</b>
        </div>
        <div className="stat">
          Customer replies by case<b>{o.replied}</b>
        </div>
        <p>
          {preview ? (
            "Use Operations to take over a fictional chat. Try the no-reply scenario in Judge."
          ) : (
            <>
              {o.unclaimed} timed out with no desk reply. A late customer
              message restarts the bot. Reminder and handoff intervals are{" "}
              {o.reminder_seconds}s each.
            </>
          )}
        </p>
        {!reviewAdmin && o.states.Human > 0 && (
          <button onClick={() => open("Human")}>Open human queue</button>
        )}
        {!reviewAdmin && exceptions.length > 0 && (
          <button onClick={() => open("Review")}>
            Review failed updates <ArrowUpRight size={16} />
          </button>
        )}
      </div>
      <div className="board wide">
        <h3>
          Brand performance <em>{o.brands} brands</em>
        </h3>
        <div className="tabscroll">
          <table>
            <thead>
              <tr>
                <th>Brand</th>
                <th>NDRs</th>
                <th>Resolved</th>
                <th>Human</th>
                <th>Resolution rate</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(brands)
                .sort((a, b) => b[1].n - a[1].n)
                .map(([k, b]) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{b.n}</td>
                    <td>{b.done}</td>
                    <td>{b.human}</td>
                    <td>
                      <Rate value={b.done} total={b.n} />
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="board">
        <h3>Brand policies</h3>
        {Object.entries(o.brands_config).map(([name, policy]) => (
          <div className="policy" key={name}>
            <b>{name}</b>
            <p>{policy.languages.join(" · ")}</p>
            <p>
              {policy.allowed_actions
                .map((a) => a.replace("_", " "))
                .join(", ")}
            </p>
          </div>
        ))}
        <p>
          Other brands use the default four languages and all supported recovery
          actions.
        </p>
      </div>
    </div>
  );
}
// The next day can be Sunday in India. Use the next allowed day for guided examples.
const saturday =
  new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
  }).format(new Date()) === "Sat";
const scenarios = [
  [
    "CUSTOMER_NOT_REACHABLE",
    "hi",
    saturday ? "परसों सुबह आना" : "कल सुबह आना",
    "हाँ",
  ],
  [
    "ADDRESS_ISSUE",
    "en",
    "Flat 302, Park Road, near SBI ATM, 999999",
    "560038",
    "Yes",
  ],
  ["COD_NOT_READY", "ta", "ஆன்லைனில் செலுத்தலாமா?", "ஆம்"],
  ["CUSTOMER_REFUSED", "hi", "अब नहीं चाहिए, वापस ले जाइए।", "हाँ"],
  [
    "FUTURE_DELIVERY_REQUESTED",
    "en",
    "Sunday morning",
    saturday ? "Day after tomorrow afternoon" : "Tomorrow afternoon",
    "Yes",
  ],
  ["CUSTOMER_NOT_REACHABLE", "en", "STOP"],
  ["COD_NOT_READY", "en", "Give me a discount"],
  ["CUSTOMER_REFUSED", "en", "You are useless idiots"],
  ["CUSTOMER_NOT_REACHABLE", "hi"],
];
const names = [
  "Reschedule",
  "Correct address",
  "Switch to prepaid",
  "Confirm return",
  "Reject Sunday",
  "Opt out",
  "No discounts",
  "Close abuse",
  "No reply · voice",
];
const goals = [
  "reattempt",
  "address_update",
  "prepaid",
  "rto",
  "reattempt",
  "opt_out",
  "no_promise",
  "close_politely",
  "no_reply",
];
function Judge() {
  const [index, pick] = state(0),
    [lang, change] = state("hi"),
    [turns, save] = state([]),
    [session, set] = state(null),
    [text, type] = state(""),
    [error, warn] = state(""),
    [busy, wait] = state(false);
  const seq = React.useRef(0);
  async function play(n, l, items) {
    const i = ++seq.current;
    wait(true);
    warn("");
    try {
      const r = await api("judge/replay", {
        reason: scenarios[n][0],
        language: l,
        silence: n === 8,
        turns: items,
      });
      if (i === seq.current) {
        set(r);
        save(items);
        type("");
      }
    } catch (e) {
      if (i === seq.current) warn(e.message);
    } finally {
      if (i === seq.current) wait(false);
    }
  }
  function reset(n, l) {
    pick(n);
    change(l);
    set(null);
    save([]);
    play(n, l, []);
  }
  effect(() => {
    play(0, "hi", []);
  }, []);
  const guided = turns.every((line, i) => line === scenarios[index][2 + i]);
  const next = guided && scenarios[index][2 + turns.length];
  const goal = goals[index];
  const complete = session && !busy && guided && !next;
  const actual = session?.decision;
  const match =
    actual === goal &&
    (index !== 1 || session?.outcome?.pincode === "560038") &&
    (index !== 4 || session?.outcome?.slot === "afternoon") &&
    (index !== 0 || session?.outcome?.slot === "morning") &&
    (index !== 8 || (session?.voice_preview && session?.state === "Human"));
  const active = session?.state === "Waiting" && turns.length < 12;
  return (
    <div className="panes lab">
      <aside>
        <h3>Test scenarios</h3>
        <div className="list">
          {names.map((name, i) => (
            <button
              key={i}
              className={index === i ? "active" : ""}
              onClick={() => reset(i, scenarios[i][1])}
            >
              <span>
                {name}
                <small>{reasons[scenarios[i][0]]}</small>
              </span>
              <em>{scenarios[i][1].toUpperCase()}</em>
            </button>
          ))}
        </div>
      </aside>
      <div className="conversation">
        <h3>
          Customer view
          <select
            aria-label="Language"
            value={lang}
            onChange={(e) => reset(index, e.target.value)}
          >
            {["en", "hinglish", "hi", "ta"].map((l) => (
              <option key={l} value={l}>
                {languages[l]}
              </option>
            ))}
          </select>
          <button onClick={() => reset(index, lang)}>Reset</button>
        </h3>
        {session && <Bubble c={session} customer={true} />}
        {error && <div role="alert">{error}</div>}
        {active && next && (
          <button
            className="suggest"
            disabled={busy}
            onClick={() => play(index, lang, [...turns, next])}
          >
            Try “{next}”
          </button>
        )}
        {active ? (
          <form
            className="compose"
            onSubmit={(e) => {
              e.preventDefault();
              play(index, lang, [...turns, text]);
            }}
          >
            <input
              maxLength={400}
              value={text}
              onChange={(e) => type(e.target.value)}
              placeholder="Type a fictional reply"
            />
            <button aria-label="Send" disabled={busy || !text.trim()}>
              <Send size={18} />
            </button>
          </form>
        ) : (
          <p>{busy ? "Opening…" : "Reset to try another reply."}</p>
        )}
      </div>
      <aside className="timeline">
        <h3>Simulated outcome</h3>
        <div className="result pinned" role="status">
          <strong>
            {busy
              ? "Updating…"
              : session?.outcome
                ? session.state
                : session?.pending
                  ? "Awaiting confirmation"
                  : session?.state || "Unavailable"}
          </strong>
          <p>
            {session?.outcome ? "Simulated write" : "No write"}
            {(session?.outcome || session?.pending) &&
              " · " +
                (session.outcome || session.pending).action.replaceAll(
                  "_",
                  " ",
                )}
          </p>
          {Object.entries(session?.outcome || session?.pending || {})
            .filter(([k]) => k !== "action")
            .map(([k, v]) => (
              <p key={k}>
                {k} · {String(v)}
              </p>
            ))}
        </div>
        <div className="list" key={index + "-" + lang + "-" + turns.length}>
          {session && (
            <div className="judgeReport">
              <b>
                {!guided
                  ? "Custom conversation"
                  : complete
                    ? match
                      ? "Matched"
                      : "Check result"
                    : "In progress"}
              </b>
              <p>
                Scenario goal · {goal.replaceAll("_", " ")}
                <br />
                Current · {actual?.replaceAll("_", " ")}
              </p>
              <details>
                <summary>View simulation JSON</summary>
                <pre>
                  {JSON.stringify(
                    {
                      state: session.state,
                      language: session.language,
                      decision: actual,
                      pending: session.pending,
                      outcome: session.outcome,
                      simulated_writes: session.events.filter((e) =>
                        e.label.startsWith("Simulated write"),
                      ).length,
                    },
                    null,
                    2,
                  )}
                </pre>
              </details>
            </div>
          )}
          {session?.voice_preview && (
            <div className="result">
              <strong>Voice preview · {session.voice_preview[0]}</strong>
              <p>{session.voice_preview[2]}</p>
              {window.speechSynthesis && (
                <button
                  onClick={() => {
                    const speech = new SpeechSynthesisUtterance(
                      session.voice_preview[2],
                    );
                    speech.lang = session.voice_preview[0];
                    window.speechSynthesis.cancel();
                    window.speechSynthesis.speak(speech);
                  }}
                >
                  Play preview
                </button>
              )}
            </div>
          )}
          {session?.events
            .slice()
            .reverse()
            .map((e, i) => (
              <div key={i} className="event">
                {e.label}
              </div>
            ))}
        </div>
        <p>Local rules only. No external calls. Test PIN 999999 is rejected.</p>
      </aside>
    </div>
  );
}

function ReviewChoices() {
  return <section className="demoChoices" aria-label="Evaluator access">
    <div className="eyebrow">RELAY · EVALUATOR ACCESS</div>
    <h2>Explore Relay</h2>
    <p>No password needed. Use fictional customer details. Operations writes to a separate official sandbox.</p>
    {[
      ["operations","Recover a shipment, open customer chat or take over."],
      ["admin","View your sandbox metrics and brand policies. Read only."],
      ["judge","Try multilingual scenarios without writing to the TMS."],
    ].map(([key,desc]) => <a key={key} href={"/?review="+key}>
      <div><strong>Continue as {roles[key]}</strong><small>{desc}</small></div><ArrowUpRight size={19}/>
    </a>)}
  </section>
}
function DemoChoices() {
  return (
    <section className="demoChoices">
      <div className="eyebrow">RELAY · INTERACTIVE DEMO</div>
      <h2>Try the delivery desk</h2>
      <p>
        No password needed. Use fictional details only. These examples never
        change a real shipment.
      </p>
      {[
        ["judge", "Judge", "Chat with the agent and inspect the outcome."],
        [
          "operations",
          "Operations",
          "Open customer chat, take over and resume the bot.",
        ],
        ["admin", "Admin", "Review recovery rates and handoffs."],
      ].map(([slug, role, description]) => (
        <a key={slug} href={"/?demo=" + slug}>
          <div>
            <strong>Try {role}</strong>
            <small>{description}</small>
          </div>
          <ArrowUpRight size={19} />
        </a>
      ))}
    </section>
  );
}
function Login() {
  const [showReview,enableReview] = state(false);
  const [showDemo, enableDemo] = state(false);
  effect(() => {
    fetch("/health")
      .then((r) => r.json())
      .then(info=>{enableReview(info.evaluator_access === true);enableDemo(info.public_demo === true && !info.evaluator_access)})
      .catch(() => {});
  }, []);
  const [role, pickRole] = state("");
  const [error, warn] = state(""),
    [busy, setBusy] = state(false);
  async function login(e) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true);
    warn("");
    try {
      await api("auth/login", {
        email: data.get("email"),
        role,
        password: data.get("password"),
        remember: data.has("remember"),
      });
      location.reload();
    } catch (e) {
      warn(e.message);
      setBusy(false);
    }
  }
  return (
    <div className={showReview || showDemo ? "entry withDemo" : "entry"}>
      {showReview && <ReviewChoices />}{showDemo && <DemoChoices />}
      <form className="access" onSubmit={login}>
        <div className="wordmark">
          <Truck size={28} />
          Relay
        </div>
        <div>
          <h1>{showReview || showDemo ? "Staff sign in" : "Sign in to the desk"}</h1>
          <p>Select the role assigned to your account.</p>
        </div>
        <label>
          Sign in as
          <select
            name="role"
            value={role}
            required
            onChange={(e) => pickRole(e.target.value)}
          >
            <option value="" disabled>
              Choose a role
            </option>
            {Object.entries(roles).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {role && <small>{hints[role]}</small>}
        </label>
        <label>
          Email address
          <input
            autoComplete="username"
            type="email"
            name="email"
            required
            placeholder="you@company.com"
          />
        </label>
        <label>
          Password
          <input
            autoComplete="current-password"
            type="password"
            name="password"
            required
            placeholder="Enter your password"
          />
        </label>
        <label className="remember">
          <input type="checkbox" name="remember" />
          Keep me signed in for 7 days
        </label>
        {error && <div role="alert">{error}</div>}
        <button disabled={busy}>
          {busy ? "Signing in…" : "Sign in"} <ArrowUpRight size={18} />
        </button>
        <small>Need access? Contact your desk administrator.</small>
      </form>
    </div>
  );
}
function App() {
  const [queue, view] = state(false);
  const [data, set] = state(null),
    [c, select] = state(null),
    [id, pick] = state(ticket),
    [queueLang, setQueueLang] = state(""),
    [search, find] = state(""),
    [status, filter] = state("All states"),
    [reason, choose] = state("All reasons"),
    [msg, type] = state(""),
    [error, warn] = state(""),
    [busy, loading] = state(false),
    [page, go] = state(0);
  const version = React.useRef(0);
  const pendingPoll = React.useRef(false);
  const currentId = React.useRef(id);
  currentId.current = id;
  async function refresh() {
    if (id !== currentId.current) return;
    const seq = ++version.current;
    try {
      let result = ticket ? null : await api("cases");
      let key =
        ticket ||
        (result.rows.some((r) => r.id === id) ? id : result.rows[0]?.id);
      let detail = key && !reviewAdmin ? await api((ticket ? "chat/" : "cases/") + key) : null;
      if (seq !== version.current) return;
      if (
        data &&
        result &&
        (data.user.email !== result.user.email ||
          data.user.role !== result.user.role)
      ) {
        location.reload();
        return;
      }
      warn((prev) =>
        prev === "Sign in" || prev === "Failed to fetch" ? "" : prev,
      );
      set(result);
      select(detail);
      if (key && key !== id) {
        pick(key);
        type("");
      }
    } catch (e) {
      if (e.message === "Sign in") {
        set(null);
        type("");
        select(null);
        pick("");
      }
      warn(e.message);
    }
  }
  effect(() => {
    pendingPoll.current = true;
    refresh().finally(()=>{pendingPoll.current=false});
    let t = setInterval(async () => {
      if (pendingPoll.current || document.hidden) return;
      pendingPoll.current = true;
      try {
        await refresh();
      } finally {
        pendingPoll.current = false;
      }
    }, 3500);
    return () => {
      clearInterval(t);
      version.current++;
    };
  }, [id]);
  async function action(a, text = "action") {
    if (busy || !text.trim()) return;
    loading(true);
    warn("");
    try {
      await api(
        ticket ? "chat/" + ticket : "cases/" + id + "/" + a,
        ticket ? { text, seen_messages: c.messages.length } : text,
      );
      type("");
      await refresh();
    } catch (e) {
      if (e.message === "Sign in") {
        set(null);
        type("");
        select(null);
        pick("");
      }
      warn(e.message);
    } finally {
      loading(false);
    }
  }
  async function changeLanguage(language) {
    if (busy) return;
    loading(true);
    warn("");
    try {
      await api("chat/" + ticket + "/language", { language });
      await refresh();
    } catch (e) {
      warn(e.message);
    } finally {
      loading(false);
    }
  }
  const visibleRows = (data?.rows || []).filter(
    (r) =>
      (!queueLang || r.lang === queueLang) &&
      (status === "All states" || r.state === status) &&
      (reason === "All reasons" || r.reason === reason) &&
      [r.brand, r.awb, r.lang, englishNames[r.lang], languages[r.lang]]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const pageRows = visibleRows.slice(page * 25, page * 25 + 25);
  const firstVisible = pageRows[0]?.id;
  effect(() => {
    if (
      ticket ||
      !data ||
      busy ||
      data.user.role === "judge" ||
      (data.user.role === "admin" && !queue)
    )
      return;
    if (page && !pageRows.length) {
      go(Math.max(0, Math.ceil(visibleRows.length / 25) - 1));
      return;
    }
    if (firstVisible && !pageRows.some((r) => r.id === id)) {
      pick(firstVisible);
      type("");
      select(null);
    }
  }, [id, firstVisible, page, data, busy, queue]);
  const notice = error && (
    <div role="alert" onClick={() => warn("")}>
      {error} ×
    </div>
  );
  if (error === "Sign in") return <Login />;
  const judge = data?.user?.role === "judge";
  const compose = (
    <form
      className="compose"
      onSubmit={(e) => {
        e.preventDefault();
        action("reply", msg);
      }}
    >
      <input
        maxLength={1500}
        placeholder={
          ticket ? prompts[c?.lang] || "Type a message" : "Reply as operations"
        }
        value={msg}
        onChange={(e) => type(e.target.value)}
      />
      <button aria-label="Send" disabled={busy || !msg.trim()}>
        <Send size={18} />
      </button>
    </form>
  );
  if (ticket)
    return c ? (
      <main className="phone">
        <header>
          <Truck />
          <div>
            <strong>{c.brand} delivery</strong>
            <small>
              {c.awb} · {c.state}
            </small>
          </div>
        </header>
        {["Waiting", "Human"].includes(c.state) && c.languages && (
          <div className="languageBar">
            <span>Language · भाषा · மொழி</span>
            <select
              aria-label="Reply language"
              disabled={busy}
              value={c.language}
              onChange={(e) => changeLanguage(e.target.value)}
            >
              <option value="auto">Auto · {languages[c.lang]}</option>
              {c.languages.map((l) => (
                <option key={l} value={l}>
                  {languages[l]}
                </option>
              ))}
            </select>
          </div>
        )}
        {reviewing && <div className="deskHint">Evaluator sandbox · Use fictional information only.</div>}
        {preview && (
          <div className="deskHint">
            Demo customer · Use fictional details only. No real shipments
            change.
          </div>
        )}
        <Bubble c={c} customer={true} />
        {notice}
        {c.confirming && !msg && (
          <div className="quick">
            {(
              {
                hi: ["हाँ", "नहीं"],
                ta: ["ஆம்", "இல்லை"],
                en: ["Yes", "No"],
                hinglish: ["Haan", "Nahi"],
              }[c.lang] || []
            ).map((answer) => (
              <button
                key={answer}
                disabled={busy}
                onClick={() => action("reply", answer)}
              >
                {answer}
              </button>
            ))}
          </div>
        )}
        {c.state === "Opted out" ? <p>Messages stopped</p> : compose}
      </main>
    ) : (
      notice || "Opening chat…"
    );
  if (!data && (preview || reviewing) && error)
    return (
      <div className="entry">
        <div className="access">
          <h1>Workspace unavailable</h1>
          <p>{error}</p>
          <a href="/">Back to the desk</a>
        </div>
      </div>
    );
  if (!data) return notice || "Connecting to desk…";
  const admin = data.user.role === "admin";
  function openQueue(stateName) {
    filter(stateName);
    view(true);
    go(0);
    find("");
    choose("All reasons");
    setQueueLang("");
    const first = data.rows.find(
      (r) => stateName === "All states" || r.state === stateName,
    );
    if (first) {
      pick(first.id);
      type("");
      if (id !== first.id) select(null);
    }
  }
  const rows = visibleRows;
  const metrics = [
    [MessagesSquare, "Contacted", data.contacted, "Opening messages"],
    [CircleCheck, "Resolved", data.resolved, "Confirmed updates"],
    [
      PackageCheck,
      "Rescue rate",
      <Rate value={data.delivered} total={data.rows.length} />,
      data.delivered + " delivered · " + data.rescued + " recovery actions",
    ],
    [
      Timer,
      "Median resolution",
      data.median == null
        ? "—"
        : data.median < 60
          ? data.median + "s"
          : Math.round(data.median / 60) + "m",
      "From first contact",
    ],
  ];
  return (
    <>
      <header>
        <div className="brand">
          <Truck /> Relay
        </div>
        <span>
          {admin
            ? "Administration"
            : judge
              ? "Scenario lab"
              : "Operations desk"}
        </span>
        <div className="right">
          <Radio size={16} />
          {judge
            ? "Simulation only"
            : data.rehearsal
              ? "Local TMS rehearsal"
              : data.demo
                ? "Local demo"
                : "TMS mode"}
        </div>
        <span className="role">{data.user.role}</span>
        <button
          className="exit"
          onClick={async () => {
            try {
              if (preview || reviewing) {
                location.assign("/");
                return;
              }
              await api("auth/logout", {});
              location.reload();
            } catch (e) {
              warn(e.message);
            }
          }}
        >
          {reviewing ? "Exit workspace" : preview ? "Exit demo" : "Sign out"}
        </button>
      </header>
      <main>
        {reviewing && <nav className="demoNav" aria-label="Evaluator roles">
            <strong>{judge ? "Scenario lab · no writes" : reviewAdmin ? "Sandbox overview · read only" : "Official evaluator sandbox"}</strong>
            {["operations","admin","judge"].map(role=><a key={role} aria-current={role===reviewRole?"page":undefined} href={"/?review="+role}>{roles[role]}</a>)}
          </nav>}
        {reviewing && !judge && !admin && data.rows.length < 50 &&
            <button disabled={busy} onClick={async()=>{
              loading(true); warn("");
              try {
                await api("more",{});
                filter("All states"); choose("All reasons"); setQueueLang(""); find(""); go(0);
                await refresh();
              } catch(e){warn(e.message)} finally {loading(false)}
            }}>{busy ? "Please wait…" : "Load more shipments"}</button>}
          {reviewing && !judge && <p>{reviewAdmin ?
          "These metrics cover your evaluator shipments. Open Operations in this browser to try a recovery." :
          "Open Customer chat and request a delivery slot. Confirm after checking the date. Use fictional details only."}</p>}
        {preview && (
          <nav className="demoNav" aria-label="Demo roles">
            <strong>Fictional shipments only</strong>
            {["judge", "operations", "admin"].map((role) => (
              <a
                key={role}
                aria-current={role === previewRole ? "page" : undefined}
                href={"/?demo=" + role}
              >
                {roles[role]}
              </a>
            ))}
            {!judge && (
              <button
                onClick={async () => {
                  try {
                    await api("reset", {});
                    location.reload();
                  } catch (e) {
                    warn(e.message);
                  }
                }}
              >
                Reset demo
              </button>
            )}
          </nav>
        )}
        {preview && !judge && (!admin || queue) && (
          <p>
            Choose a shipment and open Customer chat. Try “कल सुबह” or “pay
            online”, then confirm. Use Take over to reply as staff.
          </p>
        )}
        <div className="heading">
          <div>
            <label>LAST MILE / NDR</label>
            <h1>
              {admin && !queue
                ? "Recovery overview"
                : judge
                  ? "Try the delivery agent"
                  : "Delivery recovery"}
            </h1>
            {judge && (
              <p>
                Your replies decide the result. Use the suggested replies to
                follow a scenario. No shipment changes.
              </p>
            )}
          </div>
          {admin && !reviewing && (
            <button
              onClick={() => (queue ? view(false) : openQueue("All states"))}
            >
              {queue ? "Back to overview" : "Open operations desk"}
            </button>
          )}
          {c &&
            pageRows.some((r) => r.id === c.id) &&
            !judge &&
            (!admin || queue) && (
              <a href={chatLink(c.id)} target="_blank" rel="noreferrer">
                Customer chat <ExternalLink size={16} />
              </a>
            )}
        </div>
        {notice}
        {judge ? (
          <Judge />
        ) : (
          <>
            {" "}
            <section>
              {metrics.map(([Icon, title, num, note]) => (
                <article key={title}>
                  <Icon size={19} />
                  {title}
                  <strong>{num}</strong>
                  <small>{note}</small>
                </article>
              ))}
            </section>
            {admin && !queue ? (
              <Admin data={data} open={openQueue} />
            ) : (
              <div className="panes">
                <aside>
                  <h3>
                    Shipment queue <em>{rows.length}</em>
                    <select
                      className="queueLang"
                      aria-label="Filter language"
                      value={queueLang}
                      onChange={(e) => {
                        setQueueLang(e.target.value);
                        go(0);
                      }}
                    >
                      <option value="">All languages</option>
                      {Object.entries(englishNames).map(([code, label]) => (
                        <option key={code} value={code}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </h3>
                  <div className="search">
                    <Search size={17} />
                    <input
                      placeholder="Search AWB, brand or language"
                      value={search}
                      onChange={(e) => {
                        find(e.target.value);
                        go(0);
                      }}
                    />
                  </div>
                  <div className="filters">
                    <select
                      aria-label="State"
                      value={status}
                      onChange={(e) => {
                        filter(e.target.value);
                        go(0);
                      }}
                    >
                      {[
                        "All states",
                        "Waiting",
                        "Human",
                        "Review",
                        "Syncing",
                        "Closed",
                        "Resolved",
                        "Opted out",
                      ].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                    <select
                      aria-label="Reason"
                      value={reason}
                      onChange={(e) => {
                        choose(e.target.value);
                        go(0);
                      }}
                    >
                      <option>All reasons</option>
                      {Object.entries(reasons).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="list">
                    {pageRows.map((r) => (
                      <button
                        key={r.id}
                        className={r.id === id ? "active" : ""}
                        onClick={() => {
                          pick(r.id);
                          type("");
                          if (id !== r.id) select(null);
                        }}
                      >
                        <span>
                          {r.awb}
                          <small>
                            {r.brand} · {reasons[r.reason]} ·{" "}
                            {englishNames[r.lang]}
                          </small>
                        </span>
                        <em className={r.state}>{r.state}</em>
                      </button>
                    ))}
                    {!rows.length && <p>No matching shipments</p>}
                  </div>
                  {rows.length > 25 && (
                    <div className="filters">
                      <button disabled={!page} onClick={() => go(page - 1)}>
                        Previous
                      </button>
                      {page + 1}
                      <button
                        disabled={(page + 1) * 25 >= rows.length}
                        onClick={() => go(page + 1)}
                      >
                        Next
                      </button>
                    </div>
                  )}
                </aside>
                {c && pageRows.some((r) => r.id === c.id) && (
                  <>
                    <div className="conversation">
                      <h3>
                        <UserRound size={18} />
                        {c.brand} <small>{englishNames[c.lang]}</small>
                        {!judge &&
                          (data.user.role === "admin" ||
                            ["Waiting", "Human"].includes(c.state)) &&
                          ["Waiting", "Human", "Review", "Syncing"].includes(
                            c.state,
                          ) && (
                            <button
                              disabled={busy}
                              onClick={() =>
                                action(
                                  c.state === "Human"
                                    ? "release"
                                    : c.state === "Waiting"
                                      ? "take"
                                      : "retry",
                                )
                              }
                            >
                              <Headphones size={15} />
                              {c.state === "Human"
                                ? "Resume bot"
                                : c.state === "Waiting"
                                  ? "Take over"
                                  : "Retry sync"}
                            </button>
                          )}
                      </h3>
                      {c.state === "Human" && (
                        <div className="deskHint">
                          {c.unclaimed
                            ? "No reply yet. A customer message will restart the bot. Sending a desk reply keeps you in control."
                            : "You control this chat. Select Resume bot before testing automation."}{" "}
                          <a
                            href={chatLink(c.id)}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Reply as customer ↗
                          </a>
                        </div>
                      )}
                      <Bubble c={c} customer={false} />
                      {c.state === "Human" ? (
                        compose
                      ) : (
                        <footer>
                          {c.state} · {c.awb}
                          {!judge && (
                            <a
                              href={chatLink(c.id)}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Open chat <ArrowUpRight size={14} />
                            </a>
                          )}
                        </footer>
                      )}
                    </div>
                    <aside className="timeline">
                      <h3>
                        <History size={18} />
                        Activity
                      </h3>
                      <div className="result pinned" role="status">
                        <strong>
                          {c.proposal ? "Awaiting confirmation" : c.state}
                        </strong>
                        <p>
                          {c.outcome
                            ? [
                                c.outcome.action.replaceAll("_", " "),
                                c.outcome.date,
                                c.outcome.slot,
                              ]
                                .filter(Boolean)
                                .join(" · ")
                            : c.proposal?.replaceAll("_", " ") ||
                              (c.unclaimed ? "No customer reply" : c.awb)}
                        </p>
                      </div>
                      <div className="list" key={c.id + "-" + c.events.length}>
                        {c.events
                          .slice()
                          .reverse()
                          .map((e, i) => (
                            <div className="event" key={i}>
                              {e.label}
                              <small>{time(e.time)}</small>
                            </div>
                          ))}
                      </div>
                      {c.final && <p>{reviewing ? "Sandbox result" : "Verified"} · {c.final}</p>}
                      {c.state === "Resolved" &&
                        !c.final &&
                        c.outcome?.action !== "rto" && (
                          <div className="verify">
                            <small>{reviewing ? "Record sandbox result" : "Record verified courier result"}</small>
                            {["delivered", "returned"].map((v) => (
                              <button
                                key={v}
                                disabled={busy}
                                onClick={() => {
                                  if (
                                    window.confirm(
                                      reviewing ? "Record " + v + " for this sandbox only? This result is final and will not update the courier." : "Verified " +
                                        v +
                                        " with courier? This records the final result.",
                                    )
                                  )
                                    action(v);
                                }}
                              >
                                {v[0].toUpperCase() + v.slice(1)}
                              </button>
                            ))}
                          </div>
                        )}
                    </aside>
                  </>
                )}
              </div>
            )}
            <p>
              {data.cost != null && <b>₹{data.cost} per verified rescue · </b>}
              {reviewing ? "Rescue rate uses deliveries marked Delivered in this workspace only. This does not update the courier." : "Rescue rate uses desk-verified deliveries divided by all NDRs. A scheduled retry alone does not count."}
            </p>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
