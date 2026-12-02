import { SiteHeader } from "@/components/SiteHeader";
import { Footer } from "@/components/Footer";
import { BuyButton } from "@/components/BuyButton";
import { JsonLd } from "@/components/JsonLd";
import { BreadcrumbNav } from "@/components/BreadcrumbNav";
import Link from "next/link";
import { contentByPath } from "@/lib/content";
import { breadcrumbJsonLd, productJsonLd } from "@/lib/schema";

const entry = contentByPath("/pricing")!;

export const metadata = {
  title: entry.title,
  description: entry.description,
  alternates: { canonical: entry.path },
};

// One credit unit throughout this page. Each panel (one adapted page of
// dialogue/SFX bubbles) costs 2 credits — matches server/main.py's
// CREDITS_PER_PANEL. Keeping PAGE_CREDITS here means the $/page figures
// below are derived, not separately hand-typed.
const CREDITS_PER_PANEL = 2; // server/main.py CREDITS_PER_PANEL
const PANELS_PER_PAGE = 8; // typical dialogue panels in a manga page
const PAGE_CREDITS = CREDITS_PER_PANEL * PANELS_PER_PAGE; // = 16

type Pack = { name: string; price: number; credits: number; blurb: string; priceId?: string };

// Price IDs come from Paddle's own dashboard once a real product/price
// exists there (this project has no API credentials to create them,
// only to receive webhooks about them - server/paddle.py) - unset until
// then, which is why BuyButton degrades to "not live yet" rather than
// erroring when priceId is undefined.
const PACKS: Pack[] = [
  {
    name: "Starter",
    price: 10,
    credits: 500,
    blurb: "One-time bundle. Valid for 12 months from purchase.",
    priceId: process.env.NEXT_PUBLIC_PADDLE_PRICE_STARTER,
  },
  {
    name: "Standard",
    price: 25,
    credits: 1500,
    blurb: "Better per-credit rate. Valid for 12 months from purchase.",
    priceId: process.env.NEXT_PUBLIC_PADDLE_PRICE_STANDARD,
  },
  {
    name: "Pro",
    price: 60,
    credits: 4000,
    blurb: "Best value. For a full project in one purchase. Valid 12 months.",
    priceId: process.env.NEXT_PUBLIC_PADDLE_PRICE_PRO,
  },
];

function perPage(price: number, credits: number): string {
  return ((price / credits) * PAGE_CREDITS).toFixed(2);
}

// Original artwork, not a screenshot - states the one fact that actually
// makes this pricing page unusual: everything below is free today, not a
// discount or a trial, because billing simply isn't wired up yet. Real
// and disclosed elsewhere in this page's prose; this just makes it
// visible at a glance instead of hero copy alone carrying it.
function FreeRightNowPanel() {
  return (
    <div className="rounded-2xl border border-black/[0.12] bg-paper p-6 dark:border-white/[0.12] dark:bg-paper-dark sm:p-7">
      <p className="text-[10px] font-medium uppercase tracking-[0.1em] text-accent">
        Right now
      </p>
      <p className="mt-2 font-serif text-2xl text-ink dark:text-ink-dark">Free</p>
      <p className="mt-1.5 text-[13px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
        No account, no card, no limit tier - billing isn't live.
      </p>

      <div className="my-5 border-t border-dashed border-black/10 dark:border-white/10" />

      <p className="text-[10px] font-medium uppercase tracking-[0.1em] text-ink/75 dark:text-ink-dark/75">
        Building toward
      </p>
      <p className="mt-2 font-serif text-2xl text-ink/62 dark:text-ink-dark/62">
        ${PACKS[0].price}&ndash;${PACKS[2].price}
        <span className="text-[13px] font-sans text-ink/75 dark:text-ink-dark/75"> credit bundles</span>
      </p>
      <p className="mt-1.5 text-[13px] leading-relaxed text-ink/68 dark:text-ink-dark/68">
        The tiers below, once Paddle checkout goes live.
      </p>
    </div>
  );
}

export default function PricingPage() {
  const breadcrumb = breadcrumbJsonLd([
    { name: "Home", path: "/" },
    { name: "Pricing" },
  ]);
  // availability: PreOrder, not InStock - matches the page's own visible
  // disclosure that Paddle checkout isn't live yet. Structured data has
  // to agree with what a visitor actually sees, same rule the FAQ page's
  // JSON-LD follows.
  const product = productJsonLd({
    path: entry.path,
    name: "Castia credits",
    description: entry.description,
    offers: [
      { name: "Starter", price: String(PACKS[0].price), priceCurrency: "USD", description: `${PACKS[0].credits} credits, one-time, 12-month expiry` },
      { name: "Standard", price: String(PACKS[1].price), priceCurrency: "USD", description: `${PACKS[1].credits} credits, one-time, 12-month expiry` },
      { name: "Pro", price: String(PACKS[2].price), priceCurrency: "USD", description: `${PACKS[2].credits} credits, one-time, 12-month expiry` },
    ],
    availability: "https://schema.org/PreOrder",
  });

  return (
    <main className="min-h-screen px-6 pb-28 pt-8 sm:px-10">
      <JsonLd data={breadcrumb} />
      <JsonLd data={product} />
      <div className="mx-auto max-w-3xl">
        <SiteHeader active="pricing" />

        <div className="mt-10 grid grid-cols-1 gap-10 lg:grid-cols-[1.05fr_0.95fr] lg:items-center">
          <div>
            <BreadcrumbNav items={[{ name: "Home", path: "/" }, { name: "Pricing" }]} />
            <h1 className="mt-3 font-serif text-3xl text-ink dark:text-ink-dark sm:text-4xl">
              Pricing.
            </h1>
            {/* Short, not the old two-sentence hedge/caveat - the panel
                beside it (FreeRightNowPanel) already states the same
                facts (free right now, no account, the pricing below is
                what's coming) visually, so the paragraph doesn't need to
                re-explain them in prose too. Real feedback that the site
                read as text-heavy; the fuller disclosure still exists in
                this page's own meta description (entry.description
                above), untouched. */}
            <p className="mt-4 max-w-prose text-[15px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
              Free to use right now, for everyone. What's below is the
              pricing we're building toward, not what you pay today.
            </p>
          </div>
          <FreeRightNowPanel />
        </div>

        <section className="mt-12">
          <h2 className="font-serif text-xl text-ink dark:text-ink-dark">
            How credits work
          </h2>
          <p className="mt-3 max-w-prose text-[14px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
            Each adapted panel costs {CREDITS_PER_PANEL} credits. A typical
            manga/webtoon page (~{PANELS_PER_PAGE} dialogue panels) runs
            about {PAGE_CREDITS} credits — roughly
            ${((PACKS[0].price / PACKS[0].credits) * PAGE_CREDITS).toFixed(2)}/page
            at Starter rates. Very dense pages run a little higher;
            sparse ones a little lower.
          </p>
          <p className="mt-3 max-w-prose text-[14px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
            Professional manga localization freelancers typically charge $5/page
            and up just for translation, before typesetting. At Starter rates,
            a full page here — translated, adapted, and ready to typeset — costs
            a fraction of that.
          </p>
        </section>

        <section className="mt-12">
          <h2 className="font-serif text-xl text-ink dark:text-ink-dark">
            Credit bundles
          </h2>
          <p className="mt-3 max-w-prose text-[14px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
            Buy a bundle once, use credits for 12 months. No subscription,
            no recurring charge.
          </p>
          <div className="mt-6 grid gap-5 sm:grid-cols-3">
            {PACKS.map((pack) => (
              <div
                key={pack.name}
                className="rounded-2xl border border-black/[0.10] px-6 py-7 dark:border-white/[0.11]"
              >
                <p className="font-serif text-xl text-ink dark:text-ink-dark">
                  {pack.name}
                </p>
                <p className="mt-2 text-2xl text-ink dark:text-ink-dark">
                  ${pack.price}
                </p>
                <p className="mt-1 text-[13px] text-ink/75 dark:text-ink-dark/75">
                  {pack.credits.toLocaleString()} credits
                </p>
                <p className="mt-4 text-[13px] leading-relaxed text-ink/72 dark:text-ink-dark/72">
                  {pack.blurb}
                </p>
                <p className="mt-4 text-[12px] leading-relaxed text-ink/62 dark:text-ink-dark/62">
                  ~${perPage(pack.price, pack.credits)}/page
                </p>
                <div className="mt-6">
                  <BuyButton priceId={pack.priceId} label={`Buy ${pack.name}`} />
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="mt-12">
          <h2 className="font-serif text-xl text-ink dark:text-ink-dark">
            Studio &amp; Enterprise
          </h2>
          <div className="mt-6 grid gap-5 sm:grid-cols-2">
            <div className="rounded-2xl border border-dashed border-black/[0.15] px-7 py-8 dark:border-white/20">
              <p className="font-serif text-xl text-ink/78 dark:text-ink-dark/78">
                Studio
              </p>
              <p className="mt-2 text-[13px] leading-relaxed text-ink/62 dark:text-ink-dark/62">
                For teams shipping adaptations at volume.
              </p>
              <ul className="mt-5 space-y-2">
                {["Team seats", "Pooled credits", "Bulk credit discount", "Early access to the API"].map(
                  (f) => (
                    <li
                      key={f}
                      className="text-[13px] leading-relaxed text-ink/75 dark:text-ink-dark/75"
                    >
                      {f}
                    </li>
                  )
                )}
              </ul>
              <p className="mt-6 text-[12px] font-medium uppercase tracking-[0.1em] text-ink/78 dark:text-ink-dark/78">
                Coming soon
              </p>
            </div>
            <div className="rounded-2xl border border-dashed border-black/[0.15] px-7 py-8 dark:border-white/20">
              <p className="font-serif text-xl text-ink/78 dark:text-ink-dark/78">
                Enterprise
              </p>
              <p className="mt-2 text-[13px] leading-relaxed text-ink/62 dark:text-ink-dark/62">
                Custom volume, SLAs, and support.
              </p>
              <ul className="mt-5 space-y-2">
                {["Custom credit volume", "Dedicated support", "Contract & invoicing"].map(
                  (f) => (
                    <li
                      key={f}
                      className="text-[13px] leading-relaxed text-ink/75 dark:text-ink-dark/75"
                    >
                      {f}
                    </li>
                  )
                )}
              </ul>
              <p className="mt-6 text-[12px] font-medium uppercase tracking-[0.1em] text-ink/78 dark:text-ink-dark/78">
                Coming soon
              </p>
            </div>
          </div>
        </section>

        <section className="mt-12 border-t border-black/[0.10] pt-10 dark:border-white/[0.11]">
          <h2 className="font-serif text-xl text-ink dark:text-ink-dark">
            Credits, in detail
          </h2>
          <div className="mt-6 space-y-6">
            <div>
              <h3 className="text-[14px] font-medium text-ink dark:text-ink-dark">
                What happens if a generation fails?
              </h3>
              <p className="mt-1.5 max-w-prose text-[13.5px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
                Credits are debited when a job starts, before the engine
                runs, so a job can't begin without its cost already locked
                in. If the underlying model or inpainting call fails after
                that debit, the credits are refunded automatically — you're
                never charged for a run that didn't produce a result.
              </p>
            </div>
            <div>
              <h3 className="text-[14px] font-medium text-ink dark:text-ink-dark">
                Do credits expire?
              </h3>
              <p className="mt-1.5 max-w-prose text-[13.5px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
                Bundle credits are valid for 12 months from the date of purchase.
                They're never charged again on their own — once your bundle is
                used or expires, you simply buy another one.
              </p>
            </div>
            <div>
              <h3 className="text-[14px] font-medium text-ink dark:text-ink-dark">
                Refunds, once billing is live
              </h3>
              <p className="mt-1.5 max-w-prose text-[13.5px] leading-relaxed text-ink/78 dark:text-ink-dark/78">
                Failed generations are refunded automatically, as above.
                For everything else — the general refund policy once
                purchases are actually live — see the{" "}
                <Link href="/refunds" className="underline decoration-ink/20 underline-offset-4">
                  refund policy
                </Link>
                .
              </p>
            </div>
          </div>
        </section>

        <Footer />
      </div>
    </main>
  );
}
