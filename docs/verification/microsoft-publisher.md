# Microsoft publisher verification: draft for the product owner

Status: **draft, not done.** Requirements checked against Microsoft Learn on 23 Dec 2026 (sources at the end).

## Why it matters
Since November 2020, users usually cannot consent to a newly registered multi-tenant app from an unverified publisher. Microsoft's recommended company setting allows user consent only for apps from verified publishers. Without verification, most companies' staff could not connect Outlook at all.

## What we register
- Multi-tenant app in Microsoft Entra ID, work/school and personal Microsoft accounts, public client (installed on the shop's PC).
- Delegated Microsoft Graph permissions: `User.Read`, `offline_access`, `Mail.Read`, and `Mail.Send` only when a workflow needs to send.

## Needed (product owner), all free of charge
- [ ] Company domain (not `*.onmicrosoft.com`) with an email address on it
- [ ] A Microsoft Entra tenant for the company. Register the app with a **work account** in it; apps registered with a personal Microsoft account cannot be verified
- [ ] Microsoft AI Cloud Partner Program account, fully verified. Note its Partner One ID (the partner global account, not a location ID)
- [ ] The partner account's verification email uses the same domain as the app's publisher domain
- [ ] The person who does it is an Application Administrator or Cloud Application Administrator in Entra, an Admin or Accounts Admin in Partner Center, and signs in with multi-factor authentication

## Steps (once the above exists)
1. Sign in with multi-factor authentication to the Entra admin center, App registrations, Rem Foundry.
2. Branding & properties: check that the publisher domain matches the partner account's email domain.
3. "Add Partner ID to verify publisher", enter the Partner One ID, "Verify and save".
4. A blue "verified" badge appears; consent screens show it after a while.
Common errors: `MPNAccountNotVetted` (partner account not verified yet), `PublisherDomainMismatch`, `InteractionRequired` (multi-factor authentication not done in the same session).

Microsoft 365 App Certification is a separate, optional programme. It is not needed.

## Text the owner can forward to their IT administrator (shown in the app, spec 10.2)
> Our shop uses Rem Foundry, software installed on our own computer, to prepare quotes from customer emails. To connect our Outlook mailbox it needs your approval. It asks for these delegated permissions: read my profile (User.Read), stay connected (offline_access), read my mail (Mail.Read), and, if we turn on sending, send mail as me (Mail.Send). It only sends after a person here approves each message. Email is stored only on our computer; the makers of Rem Foundry receive none of it. Please grant consent for the app "Rem Foundry" (publisher: `<company>`, application ID: `<client id>`) in the Entra admin center, Enterprise applications, or approve our request in the admin consent workflow.

The admin consent link format is **not yet checked** against current documentation. Check it in M4 before putting a link in this text.

Sources: learn.microsoft.com/en-us/entra/identity-platform/publisher-verification-overview, mark-app-as-publisher-verified, troubleshoot-publisher-verification; learn.microsoft.com/en-us/entra/identity/enterprise-apps/configure-user-consent.
