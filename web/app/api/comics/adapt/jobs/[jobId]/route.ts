import { NextRequest, NextResponse } from "next/server";
import { ENGINE_API_URL } from "@/lib/api";

// Polled repeatedly while a /api/comics/adapt/start job runs - same
// shape as app/api/adapt/jobs/[jobId]/route.ts, no AbortController/
// maxDuration handling needed since each call is a fast lookup on
// server/main.py's side (server/jobs.py).
async function identityHeaders(): Promise<Record<string, string>> {
  const { auth } = await import("@/auth");
  const secret = process.env.CASTIA_INTERNAL_API_SECRET;
  const session = secret ? await auth().catch(() => null) : null;
  if (!secret || !session?.castiaUserId) return {};
  return {
    "X-Castia-Internal-Secret": secret,
    "X-Castia-User-Id": session.castiaUserId,
  };
}

export async function GET(_request: NextRequest, props: { params: Promise<{ jobId: string }> }) {
  const params = await props.params;
  let upstream: Response;
  try {
    upstream = await fetch(`${ENGINE_API_URL}/api/comics/adapt/jobs/${params.jobId}`, {
      headers: await identityHeaders(),
    });
  } catch {
    return NextResponse.json(
      { error: "CASTIA is temporarily unreachable. Please try again in a few minutes." },
      { status: 502 }
    );
  }

  const data = await upstream.json().catch(() => ({}));
  return NextResponse.json(data, { status: upstream.status });
}
