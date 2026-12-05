"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, FileText, GitCommit, ShieldCheck, Webhook, Zap } from "lucide-react";
import { Logo } from "@/components/AppShell";
import { Horizon } from "@/components/Horizon";
import { TraceTree } from "@/components/TraceTree";

const SIGNALS = ["Deployments", "Git diffs", "Logs", "Metrics", "Runbooks", "Past incidents"];

const ABOUT = [
  { icon: GitCommit, title: "Reads what changed", text: "Deployments and commits are lined up against the moment things broke." },
  { icon: Activity, title: "Tests competing causes", text: "Several hypotheses are scored against the evidence for and against them." },
  { icon: ShieldCheck, title: "Waits for a person", text: "Risky fixes need approval. Git reverts are simulated unless you enable them." },
];

const STEPS = [
  { title: "Open an incident", text: "Create one by hand, receive it from a GitHub webhook, or simulate an outage." },
  { title: "Collect evidence", text: "The agent searches logs, metrics, deployments, code and your knowledge base." },
  { title: "Rank the causes", text: "Each hypothesis gets a confidence score you can inspect." },
  { title: "Decide the fix", text: "Review the recommendation, then approve or reject it." },
];

const FEATURES = [
  { icon: Zap, title: "Outage simulator", text: "Inject a bad deploy with matching logs and metrics, and watch it being investigated." },
  { icon: FileText, title: "Postmortem export", text: "Download the investigation as Markdown or HTML." },
  { icon: Webhook, title: "GitHub webhooks", text: "Failed workflows and deployments can open incidents for you." },
];

function SectionHead({ tag, title, text }: { tag: string; title: string; text: string }) {
  return (
    <div className="mx-auto mb-10 max-w-2xl text-center">
      <span className="eyebrow">{tag}</span>
      <h2 className="mt-4 text-3xl font-semibold text-fg sm:text-4xl">{title}</h2>
      <p className="mt-3 text-fg-2">{text}</p>
    </div>
  );
}

function IconTile({ icon: Icon }: { icon: React.ElementType }) {
  return (
    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-sm border"
      style={{ background: "var(--surface-2)", borderColor: "var(--border-strong)" }}>
      <Icon className="h-5 w-5 text-fg" />
    </span>
  );
}

export default function Home() {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => setSignedIn(!!localStorage.getItem("rt_token")), []);
  const href = signedIn ? "/dashboard" : "/login";
  const cta = signedIn ? "Open dashboard" : "Open RootTrace";

  return (
    <div className="overflow-x-hidden">
      <header className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <Logo />
        <Link href={href} className="btn btn-secondary">{signedIn ? "Dashboard" : "Sign in"}</Link>
      </header>

      <main>
        <section className="relative px-4 pt-12 text-center sm:pt-20">
          <h1 className="mx-auto max-w-3xl text-balance text-4xl font-semibold leading-[1.1] text-fg sm:text-6xl sm:leading-[1.08]">
            Trace the outage back to its root.
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-base text-fg-2">
            An AI investigator for production incidents that shows the evidence behind every conclusion.
          </p>
          <Link href={href} className="btn btn-primary btn-lg mt-8">{cta}</Link>

          <div className="relative mx-auto mt-6 max-w-6xl">
            <Horizon className="absolute inset-x-0 bottom-0 h-full w-full" />
            <div className="relative mx-auto max-w-3xl pb-16 pt-10">
              <TraceTree />
              <p className="mt-3 text-xs text-fg-3">Example trace from the demo scenario</p>
            </div>
          </div>

          <ul className="mx-auto flex max-w-4xl flex-wrap justify-center gap-x-6 gap-y-2 text-sm font-medium text-fg-2 sm:gap-x-10 sm:gap-y-3">
            {SIGNALS.map((s) => <li key={s}>{s}</li>)}
          </ul>
        </section>

        <section className="mx-auto max-w-6xl px-4 pt-24 sm:px-6 sm:pt-32">
          <SectionHead tag="Introduction" title="What is RootTrace?"
            text="It investigates an incident the way an on-call engineer would: gather facts, form theories, then try to disprove them." />
          <div className="grid gap-4 md:grid-cols-3">
            {ABOUT.map((a) => (
              <div key={a.title} className="card card-interactive flex items-start gap-4 p-5">
                <IconTile icon={a.icon} />
                <div>
                  <h3 className="font-semibold text-fg">{a.title}</h3>
                  <p className="mt-1 text-sm text-fg-2">{a.text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 pt-24 sm:px-6 sm:pt-32">
          <SectionHead tag="Four steps" title="How it works" text="From the first alert to a decision." />
          <ol className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((s, i) => (
              <li key={s.title} className="card card-interactive p-5 text-center sm:p-6">
                <span className="display mx-auto flex h-14 w-14 items-center justify-center rounded-full border text-lg font-semibold"
                  style={{ borderColor: "var(--border-strong)", boxShadow: "0 0 34px rgba(255,255,255,0.14)" }}>{i + 1}</span>
                <h3 className="mt-5 text-lg font-semibold text-fg">{s.title}</h3>
                <p className="mt-2 text-sm text-fg-2">{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="mx-auto max-w-6xl px-4 py-24 sm:px-6 sm:py-32">
          <SectionHead tag="Included" title="What you get" text="Tools around the investigation itself." />
          <div className="grid gap-4 md:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="card card-interactive p-5 sm:p-6">
                <IconTile icon={f.icon} />
                <h3 className="mt-6 text-lg font-semibold text-fg sm:mt-10">{f.title}</h3>
                <p className="mt-2 text-sm text-fg-2">{f.text}</p>
              </div>
            ))}
          </div>
          <div className="mt-14 text-center">
            <Link href={href} className="btn btn-primary btn-lg">{cta}</Link>
          </div>
        </section>
      </main>
    </div>
  );
}
