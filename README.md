<p align="center">
  <a href="https://github.com/nederlandsegrondwet/ng-dealwren">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/brand/dealwren-wordmark-white.svg">
      <img src="docs/brand/dealwren-wordmark.svg" alt="DealWren" width="300">
    </picture>
  </a>
</p>

<p align="center"><strong>The open-source outreach platform that lives inside your agent, on your Claude or ChatGPT plan.</strong></p>

<p align="center">
DealWren finds companies that need what you sell, finds the person who decides, checks their email address, writes each one a personal cold email, sends it and handles the replies.
It runs on your own machine, and by default nothing goes out until you approve it.
</p>

<p align="center">
  <a href="https://github.com/nederlandsegrondwet/ng-dealwren/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/nederlandsegrondwet/ng-dealwren?style=flat&logo=github&label=stars&color=244b62&cacheSeconds=3600"></a>
  <a href="https://github.com/nederlandsegrondwet/ng-dealwren/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/nederlandsegrondwet/ng-dealwren/actions/workflows/tests.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-244b62"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-244b62?logo=python&logoColor=white">
  <a href="https://github.com/ethanplusai/sellbird"><img alt="Fork of Sellbird" src="https://img.shields.io/badge/fork%20of-Sellbird-8aa0ad"></a>
</p>

> **DealWren is built on [Sellbird](https://github.com/ethanplusai/sellbird).** Sellbird (formerly Harvey) is the open-source outreach platform created by Ethan Rogers and the Sellbird contributors, and almost everything that works well here started there. DealWren began as a fork with the idea of growing it into its own project, with its own direction and priorities. It is independent: not made by, affiliated with, or endorsed by the Sellbird team. If you like what you see, go give [Sellbird](https://github.com/ethanplusai/sellbird) a star too. Running Sellbird already? Your setup carries over: see [Switching from Sellbird](#switching-from-sellbird).

## Inside your agent

New in 0.5: DealWren lives where you already work, in Claude Code, Claude desktop and Codex. Run `dealwren connect` once (or press **Connect** in the dashboard), then ask your agent **"What needs me?"** or **"What did you do overnight?"**. It answers with a card in the chat: what DealWren did, what waits for your OK, how each campaign is doing. One click opens the full app beside the chat, already signed in.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/in-claude-dark.png">
  <img alt="Claude desktop: you ask &quot;What needs me today?&quot;, Claude answers with DealWren's Today card (people found, emails sent, conversations, what waits for you), and DealWren's Outbound page is open in the side panel with a draft and the reason that person was picked" src="docs/screenshots/in-claude-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/in-codex-dark.png">
  <img alt="Codex: you ask how the Lakewood campaign is doing, Codex answers with DealWren's campaign card (sent, replied, meetings, one email waiting for you), and DealWren's Today page is open in the side panel" src="docs/screenshots/in-codex-light.png">
</picture>

Your agent can read everything, draft, plan and explain. Approving, sending, buying and resuming are always your clicks, in the app. Your agent gets its own key with limited reach, never your dashboard token, and Set up, Your agent logs every call it makes and has a switch that cuts it off. More: [DealWren inside your agent app](docs/agent-app.md).

## The app

Today, Outbound, Calendar and Numbers each open with one sentence on where things stand. A dock at the bottom holds six places: **Today** (what your agent did and what only you can decide), **Outbound** (drafts waiting for you, replies, campaigns, finding businesses, signals, social), **Inbound** (leads from your site's forms, texts, mentions), **People** (and companies), **Calendar** (week and month, with meetings and scheduled sends) and **Numbers** (charts over time and a found-to-meeting funnel), plus **Set up**. It fits a phone and the narrow side panel of an agent app the same way.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/today-dark.png">
  <img alt="The Today page: Claude found 3 people in the last day and 4 emails wait for your OK, four headline figures with trends, the last setup step, and what needs you" src="docs/screenshots/today-light.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/outbound-dark.png">
  <img alt="The Outbound page: Claude wrote 4 emails that wait for you, and each draft opens with why that person was picked, then the email, then Approve, which only you can press" src="docs/screenshots/outbound-light.png">
</picture>

<sub>The demo data is invented: "Bookwell" selling online booking to roofers, dental practices and HVAC shops, on `.example` and `.test` domains.</sub>

## What it does

DealWren is a pipeline you can run end to end, or stop at any step.

| | What happens | More |
|---|---|---|
| **Find companies** | Searches for businesses that match your customer: free on OpenStreetMap, or on a paid source you pick. Every paid search shows its cost before it runs. | [Discovery](docs/signals-and-pipeline.md#1-discover--who-exists) |
| **Learn why they'd buy** | Reads each company's own website for the buying signals you confirmed, like no online booking, ads running or a role they're hiring for. No model calls, no cost. | [Signals](docs/signals-and-pipeline.md) |
| **Find who decides** | Finds the owner or manager named on the company's own pages, two people per company at most. | [Enrich](docs/signals-and-pipeline.md#3-enrich--who-decides) |
| **Check the address** | Learns the company's email pattern and verifies one address. Every address is marked verified, risky, guess or invalid, and only deliverable ones are ever sent to. | [Verify](docs/signals-and-pipeline.md#4-verify--can-you-reach-them) |
| **Write and send** | Writes a short sequence for each person from what it found, then sends from your Gmail, Microsoft 365 or SMTP mailbox inside your daily limit and their office hours. | [Sending](docs/approval-and-sending.md) |
| **Handle replies** | Reads every reply, drafts an answer, sets auto-replies aside, honours opt-outs at once, and hands you anything it shouldn't answer alone. | [Dashboard](docs/dashboard.md) |

Only want the list? Stop after verifying and run `dealwren export` for a sequencer-ready CSV of everything it found.

```
$ dealwren run

============================================================
DealWren is online.
============================================================
Checking pipeline state...
Decision: write_campaign (3 new prospects with no drafts)
  handler   → Elena Park, Harbor Dental Studio     interested, answer drafted
  handler   → Priya Nair, Highline Roofing         objection, answer drafted
  writer    → 2-email sequence: Phoenix HVAC hiring a dispatcher
  outbox    → 5 emails waiting for your approval
Cycle complete. Sleeping for 15 minutes.
```

## No model API bill

DealWren thinks through the Claude Code CLI on your Claude Pro or Max plan, or through Codex on a ChatGPT plan. There's no API key and no per-token billing, and DealWren throttles itself to leave room for your own work.

| | |
|---|---|
| Claude Pro or Max, or a ChatGPT plan with Codex | the subscription you already have |
| Finding businesses | **$0** on the default source, or about $0.37 per 1,000 on the cheapest paid one |
| Reading their websites | **$0**: three HTTP requests each, no model call |
| Writing and sending | your subscription and a mailbox (about $7 a month for Google Workspace) |
| Prospecting tools | **None.** No Apollo, ZoomInfo, Clearbit or Clay. |

How the loop, the budget and the isolation work: [How DealWren works](docs/how-it-works.md).

## Quick start

You need:

- **Python 3.11, 3.12 or 3.13.** macOS ships 3.9, and the newest Pythons are too new for some dependencies. `scripts/install.sh` finds a good one for you, or tells you what to install (`brew install python@3.13` on a Mac).
- **Claude Pro or Max** with the CLI signed in (`claude login`), or a **ChatGPT plan with the Codex CLI** ([Codex setup](docs/codex.md)).
- **A mailbox to send from**, ideally Google Workspace on a separate sending domain. [Microsoft 365](docs/microsoft365.md) and SMTP work too.
- **Warmup on that mailbox.** We recommend [TrulyInbox](https://trulyinbox.com/): it warms a new mailbox before cold email and keeps it out of spam after, and DealWren reads its inbox rate to tell you when you're ready.
- **An address checker.** Without one, found addresses are guesses and are never sent. We recommend [Reoon](https://www.reoon.com/email-verifier/) for its free tier (600 checks a month), and [ZeroBounce](https://www.zerobounce.net/members/signup) as well if you write to Microsoft 365 or Google Workspace domains.

Finding businesses and people is free: businesses come from OpenStreetMap, people from each company's own site. When that runs thin, we recommend [DataForSEO](https://app.dataforseo.com/register) for more businesses (about $0.37 per 1,000, $1 free to try) and [Hunter](https://hunter.io/users/sign_up) for the right person at each (25 searches a month free). `dealwren recommended` lists the one service we recommend for each job, and why.

### Let Claude set it up

```bash
git clone https://github.com/nederlandsegrondwet/ng-dealwren.git
cd ng-dealwren
claude
```

Then say **"set up DealWren for me"**. The repo's `CLAUDE.md` turns Claude Code into the setup guide: it checks where you are, installs what's missing, asks what it needs and trains DealWren on your product.

### Or do it yourself

```bash
# 1. Install. The script finds Python 3.11 to 3.13, makes .venv and installs into it.
scripts/install.sh
source .venv/bin/activate

# 2. Add credentials. Every variable is documented inline.
cp .env.example .env && $EDITOR .env

# 3. Learn your product from your website (writes dealwren.local.yaml).
dealwren train https://your-company.com

# 4. Confirm what makes a good prospect.
dealwren signals --confirm free

# 5. Find businesses. The default source is free and needs no account.
dealwren discover

# 6. Open the dashboard and start the loop.
dealwren dashboard          # prints a private link to http://127.0.0.1:5555
dealwren run
```

The script is safe to run again. Add `--browser` to install the Chromium that LinkedIn prospecting uses, or `--help` for the other options. To install by hand instead, use a Python 3.11 to 3.13:

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install --prefer-binary -e .
```

`--prefer-binary` matters on Intel Macs: it takes the newest ready-made `cryptography` instead of trying to compile a newer one.

On Linux you can also [run it with Docker](docs/docker.md).

### Connect your agent

```bash
dealwren connect
```

It finds Claude Code, Claude desktop and Codex on your machine, shows the line it will add to each, and adds them all on one yes. Then ask your agent "Open DealWren" or "What needs me?":

- **Claude Code** and **Codex** (the CLI and the app): start a new session.
- **Claude desktop**: quit it completely and open it again. It can open the dashboard in its side panel and show cards in the chat.

Or click **Connect** in the dashboard, under Set up, Your agent: one row per agent, with Connect, Reconnect (when DealWren has moved) or Remove. It works on macOS and Windows, including the Microsoft Store build of Claude desktop.

`dealwren connect claude-desktop` (or `claude`, `codex`) does just one. `dealwren connect --remove` takes DealWren out again. Nothing goes into those configs but the command and DealWren's folder: no key, no token.

ChatGPT and claude.ai in a browser connect from their own servers, so they can't reach DealWren on your machine. On a ChatGPT plan, use Codex.

## Nothing sends without you

Every outgoing email waits in the Outbox for your approval until you turn on autopilot yourself. Before anything leaves, a pre-send check with no model involved rejects unfilled merge tags, banned phrases, overlong emails, extra links and undeliverable addresses. Autopilot still holds back any email that links to a domain that isn't yours or quotes DealWren's own instructions. `dealwren sending pause` stops everything at once.

Details: [Approval and sending](docs/approval-and-sending.md) and [Legal and deliverability](docs/deliverability.md).

## Upgrading to 0.5

```bash
git pull
pip install -e .
dealwren connect        # once: adds DealWren to Claude Code, Claude desktop and Codex
dealwren dashboard
```

Your config, data and dashboard sign-in carry over, and nothing needs editing. If you added DealWren to an agent by hand before, `dealwren connect` shows the change and replaces that entry on your yes, keeping a copy of each settings file. The [changelog](CHANGELOG.md) has the full list, under "Upgrading from 0.3 and 0.4".

## Switching from Sellbird

DealWren is a fork of Sellbird. Your configuration, data, saved keys and dashboard sign-in carry over. Stop Sellbird first, then in your Sellbird clone:

```bash
git remote set-url origin https://github.com/nederlandsegrondwet/ng-dealwren.git
git pull
pip install -e .        # once, to get the `dealwren` command
dealwren dashboard
```

- On first run DealWren renames `sellbird.local.yaml` to `dealwren.local.yaml` and `data/sellbird.db` (and its log) to `data/dealwren.*`. Harvey-era `harvey.*` files move the same way. It never overwrites a file that already exists under the new name, and waits if Sellbird is still running from the folder.
- `SELLBIRD_*` (and `HARVEY_*`) environment variables still work when the `DEALWREN_*` one isn't set; rename them when convenient.
- Keys Sellbird saved in your system keychain are still found.
- The `sellbird` command is gone; use `dealwren`. Run `dealwren connect` again so your agent app points at DealWren.
- Webhooks now send `DealWren-Event`, `DealWren-Delivery` and `DealWren-Signature` headers instead of the `Sellbird-*` ones.
- If you edited the tracked `sellbird.yaml` directly, `git pull` stops with "your local changes would be overwritten". Run `git stash`, `git pull`, then `git stash pop`. Git carries your edits into `dealwren.yaml`. Better still, put your settings in `dealwren.local.yaml`, which git never touches.
- Docker: the service is now `dealwren`. Run `docker compose down`, `git pull`, `docker compose build`, then `docker compose up -d`. `SELLBIRD_UID`/`SELLBIRD_GID` are still read.

## Where your files live

Your config, knowledge and data live in one home folder. Which one, first match wins:

1. `DEALWREN_HOME`, if you set it (the Docker image sets it to `/app`).
2. A checkout: the checkout folder itself, as before.
3. Otherwise, for an installed package (`pip` or `pipx`), your user data folder:

| | Home folder |
|---|---|
| macOS | `~/Library/Application Support/dealwren` |
| Windows | `%APPDATA%\dealwren` |
| Linux | `~/.local/share/dealwren` (or `$XDG_DATA_HOME/dealwren`) |

Inside it are `dealwren.yaml` (and `dealwren.local.yaml` once you train), `.env`,
`prompts/` and `skills/`, all yours to edit. An installed package copies the defaults in on
first run and never overwrites them, so your edits survive upgrades. `data/` holds the
database, the logs and the dashboard token.

## Documentation

| Guide | What's in it |
|---|---|
| [How DealWren works](docs/how-it-works.md) | The heartbeat loop, the subscription budget, project structure and the ideas behind it |
| [Signals and the prospecting pipeline](docs/signals-and-pipeline.md) | The 29 signals, cohorts, and the discover, profile, enrich and verify stages |
| [Skills and sub-agents](docs/skills-and-agents.md) | The editable sales playbooks and which agent uses which |
| [Approval and sending](docs/approval-and-sending.md) | The Outbox, autopilot, office hours and email signatures |
| [The dashboard and the data](docs/dashboard.md) | Every screen, how sign-in works, and how the data is stored |
| [Configuration and commands](docs/configuration.md) | `.env`, `dealwren.yaml` and every command |
| [Extensions](docs/extensions.md) | Adding routes, heartbeat steps and commands from a separate package |
| [Using a ChatGPT plan (Codex)](docs/codex.md) | Running on Codex instead of Claude |
| [DealWren inside your agent app](docs/agent-app.md) | Connecting your agent, cards in the chat, and the dashboard in its side panel |
| [Inbound leads](docs/inbound-leads.md) · [Texting](docs/texting.md) · [Mentions](docs/mentions.md) · [Social](docs/social.md) · [Events](docs/events.md) | Leads from your forms, consent-first texts, brand mentions, social playbooks and webhooks |
| [Legal and deliverability](docs/deliverability.md) | The rules you're sending under, and warmup |
| [Microsoft 365](docs/microsoft365.md) · [Precleared](docs/precleared.md) | Provider setup guides |
| [Docker](docs/docker.md) · [Troubleshooting](docs/troubleshooting.md) · [Roadmap](docs/roadmap.md) | Running, fixing and what's next |

## Contributing

Pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: it covers keeping real contact data out of the repo, test email, and signing off your commits. Found a security problem? Follow [SECURITY.md](SECURITY.md) instead of opening an issue.

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## Thanks to Sellbird

DealWren would not exist without [Sellbird](https://github.com/ethanplusai/sellbird) and everyone who built it. We're grateful they released it as open source, and we keep their copyright notices, their license and their history intact. Where a fix or feature comes from Sellbird's own work, the commit says so and credits the original pull request. Fixes we make that could help Sellbird too are open for them to take, under the same license.

## License

DealWren is licensed under the [GNU Affero General Public License v3.0](LICENSE). It is a fork of [Sellbird](https://github.com/ethanplusai/sellbird); the original copyright notices are kept in [NOTICE](NOTICE). Harvey releases up to 0.3.x were released under MIT, and that code keeps its MIT notice there too.
