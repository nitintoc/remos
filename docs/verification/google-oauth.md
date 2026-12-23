# Google OAuth verification: draft for the product owner

Status: **draft, not submitted.** Placeholders in `<angle brackets>` need the product owner's details.
Requirements checked against Google's pages on 23 Dec 2026 (sources at the end). Re-check them before submitting.

## What we ask for
| Scope | Google class | Why |
|---|---|---|
| `gmail.readonly` | Restricted | Read the customer requests that arrive in the folder the owner chooses (for example "Requests"), so a workflow can prepare a quote |
| `gmail.send` | Sensitive | Send a reply **only after a person in the shop has approved its exact content**. Asked for only when a workflow needs to send |

## Needed before submitting (product owner)
- [ ] Company name, and a domain you own, verified in Google Search Console by a project owner or editor
- [ ] Public homepage on that domain describing the product (not just a login page), linking to the privacy policy
- [ ] Privacy policy on the same domain, the same link as on the consent screen. It must say how Google user data is accessed, used, stored and shared, and follow the Google API Services User Data Policy, including Limited Use
- [ ] App name "Rem Foundry", logo, user support email, developer contact email on the Branding page; branding published first
- [ ] Google Cloud project owned by the company, holding only production-ready OAuth clients
- [ ] Unlisted YouTube demo video in English (script below), recorded once the Gmail connector exists (M4)

## Prepared texts

**App description (homepage and form)**
> Rem Foundry is software that a machine shop installs on its own computer. It helps the shop turn incoming customer requests into quotes. When the owner connects Gmail, Rem Foundry reads messages in one folder the owner chooses and prepares draft replies. Nothing is sent until a person in the shop approves the exact text. Email is fetched directly from Google to the shop's computer and stored only there. The makers of Rem Foundry run no server that receives, stores or can access the shop's email.

**Scope justification: gmail.readonly**
> Rem Foundry reads customer requests (messages and their attached drawings) from a folder the user chooses, to start a quoting workflow on the user's own computer. Narrower scopes do not work: `gmail.metadata` gives no message bodies or attachments, which hold the request and the drawings; `gmail.labels` gives no messages at all; `gmail.send` and `gmail.compose` cannot read. We do not ask for `gmail.modify` or full mail access (`https://mail.google.com/`).

**Scope justification: gmail.send**
> Rem Foundry sends a reply only after a person in the shop has approved its exact content in the app. It never sends on its own. We ask for this scope only when the user creates a workflow that sends email. We use `gmail.send` instead of `gmail.compose` or `gmail.modify` because it is the narrowest scope that can send.

**Limited Use statement (privacy policy)** (check the wording against the current User Data Policy before publishing)
> Rem Foundry's use and transfer of information received from Google APIs will adhere to the Google API Services User Data Policy, including the Limited Use requirements. Gmail data is used only to provide the user-facing features described here, on the shop's own computer. It is not transferred to us or to others, not used for advertising, and not used to train general AI models. People at Rem Foundry cannot read it.

Open point for the policy: if the owner switches on an outside AI provider (decision 0001), parts of an email could be sent to that provider. The policy and in-app notice must say so. The safer option is to keep Gmail content away from outside AI unless the owner explicitly allows it per workflow. **Decision needed before M4.**

**Demo video script** (each item is a Google requirement)
1. Start in Rem Foundry, Connectors, Gmail card, "Connect".
2. Google consent screen: show the app name, and the address bar with the OAuth client ID. The scopes shown must be exactly the ones requested.
3. Choose a folder. Show a request arriving and Rem Foundry reading it (readonly in use).
4. Show the draft reply, a person approving the exact text, then sending (send in use).
5. Disconnect, showing that access is revoked.

## Written question to Google (send before applying)
> Subject: Security assessment for a locally installed app using gmail.readonly
>
> Our app, Rem Foundry, is installed by each customer on their own computer. It uses gmail.readonly and gmail.send through OAuth. Mail goes directly from Google's API to the customer's computer and is stored only there. We operate no server that receives, stores, forwards or could access Gmail data, and we cannot reach customer installations remotely. Your pages say an assessment is needed if the app stores or transmits restricted scope data on servers, or can access data from or through a third-party server. Does an app with this design need the annual security assessment? If it does, which assurance level would apply? Project number: `<number>`.

## What Google's pages say (23 Dec 2026)
- **Assessment:** needed "if you store or transmit restricted scope data on servers", or if the app "has the ability to access data from or through a third-party server". No exemption is written for apps that run only on the user's computer, so the question above is worth asking.
- **Before verification:** at most 100 new users once the "unverified app" screen is shown. In Testing mode only listed test users can sign in, and refresh tokens expire sooner. The exact period is not confirmed on the pages read.
- **Timing:** brand review 2 to 3 business days. Restricted-scope review "several weeks", and possibly months. The assessment is repeated every 12 months. Costs are not published; the assessor sets them.

Sources: support.google.com/cloud/answer/13464321, /13465431, /7454865; developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification; appdefensealliance.org/standards/casa.
