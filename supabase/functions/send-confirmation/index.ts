// Emails the confirmation link right after someone joins a group.
//
// The site calls this with the id that join_group returned. The function claims the
// signup in the database (claim_confirmation), so it mails each participant at most
// once, then sends the email to the address stored there. The caller can't choose the
// recipient or any text. If anything fails, the Python draw job sends the same email
// a few minutes later (it also runs when this function isn't deployed at all).
//
// The email is sent in the language the person picked on the site when they joined
// (stored with the signup and returned by claim_confirmation: the caller can't choose it).
// The texts must stay identical to the "confirm" emails in src/secret_santa/mailer.py:
// tests/test_mailer.py checks that they haven't drifted. They contain nothing typed in
// by whoever signed the address up, because the address hasn't been verified yet.
//
// Deploy without JWT verification (the site's publishable key isn't a JWT):
//   supabase functions deploy send-confirmation --no-verify-jwt
//
// Secrets: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM and SITE_URL
// (`supabase secrets set ...`). Use port 465: Supabase blocks outgoing SMTP on 25/587.
// SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are provided by Supabase.
//
// Logs never contain names or email addresses.

import { createClient } from "npm:@supabase/supabase-js@2";
import nodemailer from "npm:nodemailer@6";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "content-type",
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function reply(status: number, body: Record<string, unknown>): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
  });
}

function requireEnv(name: string): string {
  const value = Deno.env.get(name);
  if (!value) throw new Error(`missing environment variable ${name}`);
  return value;
}

function confirmationEmail(
  siteUrl: string,
  token: string,
  language: unknown,
): { subject: string; text: string } {
  const link = `${siteUrl.replace(/\/+$/, "")}/?confirm=${encodeURIComponent(token)}`;
  if (language === "en") {
    return {
      subject: "Confirm your Secret Santa signup",
      text: [
        "Hi,",
        "",
        "Someone signed up this email address for a Secret Santa group. If it was you, open this link to confirm, or you won't be included in the draw:",
        "",
        link,
        "",
        "If it wasn't you, ignore this email: you won't hear from us again about this signup.",
        "",
      ].join("\n"),
    };
  }
  // Serbian (Latin script) is the default, also for anything unexpected.
  return {
    subject: "Potvrdite prijavu za Tajnog Deda Mraza",
    text: [
      "Zdravo,",
      "",
      "Neko je prijavio ovu e-adresu za grupu Tajnog Deda Mraza. Ako ste to bili vi, otvorite ovaj link da potvrdite prijavu, inače nećete biti uključeni u izvlačenje:",
      "",
      link,
      "",
      "Ako to niste bili vi, ignorišite ovu poruku: nećete više dobijati poruke o ovoj prijavi.",
      "",
    ].join("\n"),
  };
}

async function sendMail(to: string, subject: string, text: string): Promise<void> {
  const port = Number(requireEnv("SMTP_PORT"));
  const transport = nodemailer.createTransport({
    host: requireEnv("SMTP_HOST"),
    port,
    secure: port === 465,
    auth: { user: requireEnv("SMTP_USER"), pass: requireEnv("SMTP_PASSWORD") },
  });
  await transport.sendMail({ from: requireEnv("SMTP_FROM"), to, subject, text });
}

Deno.serve(async (request: Request): Promise<Response> => {
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS_HEADERS });
  if (request.method !== "POST") return reply(405, { error: "Method not allowed." });

  let participantId: unknown;
  try {
    participantId = (await request.json()).participant_id;
  } catch {
    // falls through to the check below
  }
  if (typeof participantId !== "string" || !UUID.test(participantId)) {
    return reply(400, { error: "participant_id must be a UUID." });
  }

  try {
    const db = createClient(requireEnv("SUPABASE_URL"), requireEnv("SUPABASE_SERVICE_ROLE_KEY"), {
      auth: { persistSession: false },
    });

    const { data, error } = await db.rpc("claim_confirmation", { p_participant_id: participantId });
    if (error) throw new Error(`claim_confirmation failed (${error.code})`);
    const claim = Array.isArray(data) ? data[0] : null;
    // Already sent, already confirmed, or claimed by someone else: nothing to do.
    if (!claim) return reply(200, { sent: false });

    const { subject, text } = confirmationEmail(
      requireEnv("SITE_URL"),
      claim.confirm_token,
      claim.language,
    );
    await sendMail(claim.email, subject, text);

    const marked = await db.rpc("mark_notified", { p_kind: "confirm", p_ref_id: participantId });
    // The email is out. If this fails the draw job may send it once more, which is
    // harmless, so don't fail the request.
    if (marked.error) console.error(`mark_notified failed (${marked.error.code})`);
    return reply(200, { sent: true });
  } catch (error) {
    // Error messages from the SMTP server can contain addresses: log the type only.
    console.error("send-confirmation failed:", error instanceof Error ? error.name : "error");
    return reply(502, { error: "Could not send the confirmation email." });
  }
});
