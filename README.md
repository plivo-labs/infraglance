<p align="center">
  <img src="docs/logo.svg" width="72" height="72" alt="Infraglance logo">
</p>

<h1 align="center">Infraglance</h1>

<p align="center">
  <strong>Your whole AWS setup on one page: what is running, what is broken, what it costs and who can get in.</strong>
</p>

<p align="center">
  A self-hosted, read-only AWS infrastructure dashboard for every account and region. One container, no agents.
</p>

<p align="center">
  <a href="https://github.com/plivo-labs/infraglance/actions/workflows/ci.yml"><img src="https://github.com/plivo-labs/infraglance/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-blue.svg" alt="License: Apache 2.0"></a>
  <img src="https://img.shields.io/badge/python-3.12+-3776AB.svg" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/react-19-61DAFB.svg" alt="React 19">
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg" alt="PRs welcome"></a>
</p>

<p align="center">
  <a href="https://plivo-labs.github.io/infraglance/"><strong>Website</strong></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#what-it-checks">What it checks</a> ·
  <a href="#connect-your-aws-accounts">Connect AWS</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#roadmap">Roadmap</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/overview-dark.png">
  <img src="docs/screenshots/overview.png" alt="Infraglance overview: resource count, health, resources that need attention and cost by service">
</picture>

Infraglance reads your AWS accounts with read-only access every 15 minutes and turns them into one page anyone on
the team can open: an inventory of every resource, its health and last 24 hours of metrics, a map of how things
connect, the monthly bill by service and team, and who has access. It never changes anything in AWS.

> **Early days.** It covers load balancers (ALB and NLB), EC2, ECS, RDS and SQS today, with more services on the
> [roadmap](#roadmap). Feedback and contributions are very welcome.

## Quick start

See it with sample data in under a minute. No AWS account needed.

```sh
docker run --rm -p 8080:8080 ghcr.io/plivo-labs/infraglance
```

Open http://localhost:8080. The image runs on Intel and ARM, including Apple silicon. To point it at your own
accounts, see [Connect your AWS accounts](#connect-your-aws-accounts).

## Features

- **Inventory** of every resource in every account and region, grouped by a tag of your choice (such as `service`),
  with a search over all of them.
- **Health** for each resource: running state, load balancer targets, ECS tasks, dead-letter queues and firing
  CloudWatch alarms. Anything down or degraded is listed first, with the reason in plain words.
- **Last 24 hours** of CloudWatch metrics for each resource (CPU, memory, connections, free storage, queue age,
  5xx errors, response time), with sensible limits you can change.
- **Map** of how resources connect: load balancer to service, service to database, queue to dead-letter queue.
- **Cost** from Cost Explorer: month to date, a projection for the month, last month and the last 30 days, by tag and
  by AWS service, with the share that is not tagged.
- **History**: resource, untagged and unhealthy counts per day for the last 90 days, by type, with the names of
  what was added or removed each day and who did it (from CloudTrail). Export it as CSV.
- **Access**: who can get in (IAM users, single sign-on, other AWS accounts, GitHub Actions), which logins need a
  look (no MFA, old access keys, unused for 90 days), and security groups open to the internet.
- **Read-only and safe**: it only calls `Describe`, `List`, `Get` and `Lookup` APIs. The UI reads a saved snapshot, so
  opening the page never calls AWS.
- **One container**: a Python API, a React UI and a SQLite file. No database server or agents to run.

| Resource details with 24-hour metrics | Map of connections |
|---|---|
| ![Details for a database: status, a firing alarm and 24-hour charts of CPU, connections and free memory](docs/screenshots/details.png) | ![Map of load balancers, services, queues and databases and how they connect](docs/screenshots/map.png) |
| **Cost by service and tag** | **Access and internet exposure** |
| ![Cost this month and last month by service](docs/screenshots/cost.png) | ![IAM users, access keys and security groups open to the internet](docs/screenshots/access.png) |

## What it checks

Every resource also shows its firing CloudWatch alarms. Limits marked with a number turn the resource amber when
crossed, and you can change them in the config.

| Service | Health | Last 24 hours |
|---|---|---|
| **Application Load Balancer** | Healthy targets in each target group | Requests, 5xx error rate (over 1%), p95 response time |
| **Network Load Balancer** | Healthy targets in each target group | Active and new connections |
| **ECS service** | Running against desired tasks, and why a task could not start | CPU and memory of what is reserved |
| **EC2 instance** | State and failing AWS status checks | CPU, network in and out |
| **RDS database** | Status | CPU (over 80%), connections, free memory (under 1 GB), free storage (under 10%), replica lag |
| **SQS queue** | Messages landing in a dead-letter queue | Messages waiting, age of the oldest (over 1 hour) |

Connections on the map come from AWS configuration (a load balancer's target groups, a queue's dead-letter queue)
or are inferred from security group rules, and are marked so.

## Why

The AWS console shows one service in one region of one account at a time. Answering "is anything broken right
now?", "what talks to this database?" or "who can get into prod?" means opening a dozen tabs. Infraglance puts the
answers on one page that anyone on the team can open, without giving them console access.

It is not a replacement for a full monitoring stack. It has no agents, alerts or long-term storage: it is the
first page you open, and it tells you where to look next.

## Connect your AWS accounts

**1. Give it read access.** [docs/iam-policy.json](docs/iam-policy.json) is the smallest policy that covers
everything. Drop the `CostOptional`, `AccessOptional` or `ChangedByOptional` statements if you switch those off. The AWS managed
`ReadOnlyAccess` policy also works.

To read several accounts, create a role with this policy in each one. The identity Infraglance runs as needs
`sts:AssumeRole` on those roles, and each role must trust it.

**2. List your accounts** in a YAML file (the full version is [config.example.yaml](config.example.yaml)):

```yaml
group_by_tag: service
accounts:
  - name: prod
    role_arn: arn:aws:iam::111111111111:role/infraglance-readonly
    regions: [us-east-1, eu-west-1]
  - name: staging
    role_arn: arn:aws:iam::222222222222:role/infraglance-readonly
    regions: [us-east-1]
```

**3. Run it** wherever suits you. The config is read from `/etc/infraglance/config.yaml` inside the container.

<details open>
<summary><strong>Docker Compose</strong> (a laptop or a single server)</summary>

Download [compose.yaml](compose.yaml) next to your `config.yaml`, then:

```sh
docker compose up -d
```

It mounts `~/.aws` read-only so your own AWS profile is used. Pick the profile with `AWS_PROFILE=my-profile docker
compose up -d`. On an EC2 instance with an instance role, remove the `~/.aws` line and `AWS_PROFILE`.

</details>

<details>
<summary><strong>Docker</strong></summary>

```sh
docker run -d --name infraglance -p 8080:8080 \
  -v "$PWD/config.yaml:/etc/infraglance/config.yaml:ro" \
  -v "$HOME/.aws:/data/.aws:ro" -e AWS_PROFILE=my-profile \
  -v infraglance-data:/data \
  ghcr.io/plivo-labs/infraglance
```

</details>

<details>
<summary><strong>Amazon ECS, EKS or any container platform</strong></summary>

- Run the image `ghcr.io/plivo-labs/infraglance` with port `8080`. 0.25 vCPU and 512 MB of memory is plenty.
- Give the task or pod an IAM role with the [policy above](docs/iam-policy.json). No keys are needed.
- Put the config YAML in the `INFRAGLANCE_CONFIG_YAML` environment variable, or mount it at
  `/etc/infraglance/config.yaml`.
- Use `/healthz` as the health check.
- Mount a persistent volume at `/data` to keep the history across restarts. Without one everything else still
  works, but the history starts again on each restart.

</details>

Infraglance has no login of its own. Run it inside your private network or VPN, or put it behind the sign-in proxy
you already use. To upgrade, pull the new image and restart; the version is shown at the bottom of the sidebar.

### All settings

| Setting | Default | Meaning |
|---|---|---|
| `demo` | `false` | Serve sample data and never call AWS. On by default when there is no config file. |
| `poll_interval_minutes` | `15` | How often the snapshot is refreshed. |
| `group_by_tag` | `service` | Resources are grouped, and cost is reported, by the value of this tag. |
| `cost_refresh_hours` | `24` | How often cost is read from AWS Cost Explorer, which bills $0.01 per request (four per account per refresh). `0` switches cost off. |
| `access` | `true` | Read IAM logins (users, keys, roles others may assume) and security group rules open to the internet. |
| `changed_by` | `true` | Look up in CloudTrail who added or removed each resource in the history. Free: it uses the 90 days of events CloudTrail keeps without a trail, and only for resources that changed. |
| `metrics` | `true` | Read how busy each resource has been over the last 24 hours from CloudWatch, which bills $0.01 per 1,000 metrics read (two to five per resource on every refresh; stopped resources are left out). |
| `thresholds` | | Limits past which a resource counts as degraded, replacing the built-in ones: `rds.cpu` (80, percent), `rds.free_memory` (1 GB, in bytes), `rds.free_storage` (10, percent of the disk), `sqs.oldest_message` (3600, seconds), `alb.errors` (1, percent of requests). Any other metric can be given one, such as `ecs.memory`. `null` shows the number without judging it. |
| `accounts` | | The accounts and regions to read. `role_arn` is optional: without it the process's own credentials are used. |

The latest snapshot is kept in a SQLite file under `/data`. It is rebuilt on every refresh, so the volume does not
need a backup.

| Environment variable | Default | Meaning |
|---|---|---|
| `INFRAGLANCE_CONFIG` | `/etc/infraglance/config.yaml` | Path of the config file. |
| `INFRAGLANCE_CONFIG_YAML` | | The config as YAML text, for platforms where mounting a file is awkward. |
| `INFRAGLANCE_DATA_DIR` | `/data` | Where the snapshot and the daily history are kept. |
| `AWS_PROFILE`, `AWS_*` | | The usual AWS SDK settings, used when there is no instance or task role. |

## How it works

```mermaid
flowchart LR
    aws["AWS accounts<br/>(read-only roles)"] -->|every 15 min| collector[Collector]
    collector --> snapshot[("Snapshot<br/>SQLite")]
    snapshot --> api[API] --> ui[Web UI]
```

- A **collector** runs inside the app on a schedule. It has one module per AWS service, and each returns
  resources and connections in one common format ([models.py](backend/infraglance/models.py)).
- **Connections** come from AWS configuration: a load balancer's target groups, a queue's dead-letter queue.
  Where a link is only inferred from what is allowed (a security group rule), it is marked as inferred.
- The result is stored as a single **snapshot**. If a refresh fails, the last good snapshot stays.
- The **API** serves the snapshot and the **UI** only ever reads it, so pages are fast and never call AWS.

## FAQ

**Can it change or break anything in my account?**
No. It only calls read-only `Describe`, `List`, `Get` and `Lookup` APIs, and the [IAM policy](docs/iam-policy.json) has no
write actions in it. Opening the page never calls AWS either: it reads the last saved snapshot.

**What does it cost to run?**
The container itself is small. The AWS charges you will see:
CloudWatch metrics cost about $0.12 a month per resource at the default 15-minute refresh (so about $12 a month
for 100 resources), and Cost Explorer about $1.20 a month per account. Set `metrics: false` or
`cost_refresh_hours: 0` to switch either off.

**Does it replace Datadog, Grafana or CloudWatch dashboards?**
No. It keeps no history beyond 24 hours and sends no alerts. It is the first page you open to see what exists and
what looks wrong, before you dig into those tools.

**Who can see the dashboard?**
Whoever can reach the container. It has no login of its own, so run it inside your network or VPN, or put it behind
your usual sign-in proxy.

**Does it work with many accounts and regions?**
Yes. List every account and region in the config and they all appear on the same pages, with the account and
region shown on each resource. Accounts are read in parallel.

## Development

Needs [uv](https://docs.astral.sh/uv/) and Node 22.

```sh
make api     # the API on :8000, in demo mode, with reload
make ui      # the UI on :5173, proxying /api to :8000
make test    # backend tests
make lint    # ruff + TypeScript type check
make image   # build the Docker image
```

## Roadmap

Ideas we would like to add next. Open an issue if you need one of these, or something else.

- More services: Lambda, DynamoDB, ElastiCache, S3, API Gateway and CloudFront.
- Notifications to Slack when something goes down.
- Right-sizing hints from the 24-hour metrics, such as a database that never goes above 10% CPU.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to set up, test and add a new
AWS service.

## Licence

Apache 2.0. See [LICENSE](LICENSE).
