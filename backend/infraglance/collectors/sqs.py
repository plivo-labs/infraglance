"""SQS queues."""

import json
from datetime import UTC, datetime

from infraglance.collectors.base import Collected, Context, parallel
from infraglance.models import Connection


def _dead_letter_target(attrs: dict[str, str]) -> str:
    return json.loads(attrs["RedrivePolicy"]).get("deadLetterTargetArn", "") if "RedrivePolicy" in attrs else ""


def _time(seconds: str | None) -> datetime | None:
    return datetime.fromtimestamp(float(seconds), UTC) if seconds else None


def collect(ctx: Context) -> Collected:
    sqs = ctx.client("sqs")
    # A region with no queues has no QueueUrls key at all, which the search yields as None.
    urls = [u for u in sqs.get_paginator("list_queues").paginate().search("QueueUrls[]") if u]

    def describe(url: str) -> tuple[str, dict[str, str], dict[str, str]]:
        attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
        return url, attrs, sqs.list_queue_tags(QueueUrl=url).get("Tags", {})

    queues = parallel(describe, urls)  # two calls per queue, so side by side
    dead_letter_queues = {_dead_letter_target(attrs) for _, attrs, _ in queues} - {""}

    out = Collected()
    for url, attrs, tags in queues:
        arn, name = attrs["QueueArn"], url.rsplit("/", 1)[-1]
        waiting = int(attrs.get("ApproximateNumberOfMessages", 0))
        messages = f"{waiting} message{'' if waiting == 1 else 's'}"
        dead_letter = _dead_letter_target(attrs)
        if dead_letter:
            out.connections.append(Connection(source=arn, target=dead_letter, label="failed messages go to"))
        # Anything in a dead-letter queue is a message some consumer gave up on.
        failed = arn in dead_letter_queues and waiting > 0
        if arn in dead_letter_queues:  # what lands here stays until someone looks: its age is not a stuck consumer
            out.facts.not_judged.add((arn, "oldest_message"))
        out.facts.alarm_targets["QueueName", name] = arn
        out.resources.append(
            ctx.resource(
                id=arn,
                type="sqs",
                name=name,
                health="warn" if failed else "ok",
                status=f"{messages} waiting" if waiting else "Empty",
                issue=f"{messages} failed and landed in this dead-letter queue" if failed else None,
                tags=tags,
                details={
                    "messages_waiting": str(waiting),
                    "messages_in_flight": attrs.get("ApproximateNumberOfMessagesNotVisible", "0"),
                    "fifo": attrs.get("FifoQueue", "false"),
                    "dead_letter_queue": dead_letter,
                },
                created_at=_time(attrs.get("CreatedTimestamp")),
                updated_at=_time(attrs.get("LastModifiedTimestamp")),
            )
        )
    return out
