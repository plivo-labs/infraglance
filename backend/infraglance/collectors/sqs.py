"""SQS queues."""

import json

from infraglance.collectors.base import Collected, Context, parallel
from infraglance.models import Connection


def collect(ctx: Context) -> Collected:
    sqs = ctx.client("sqs")
    # A region with no queues has no QueueUrls key at all, which the search yields as None.
    urls = [u for u in sqs.get_paginator("list_queues").paginate().search("QueueUrls[]") if u]

    def describe(url: str) -> tuple[str, dict[str, str], dict[str, str]]:
        attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
        return url, attrs, sqs.list_queue_tags(QueueUrl=url).get("Tags", {})

    out = Collected()
    for url, attrs, tags in parallel(describe, urls):  # two calls per queue, so side by side
        waiting = int(attrs.get("ApproximateNumberOfMessages", 0))
        dead_letter = (
            json.loads(attrs["RedrivePolicy"]).get("deadLetterTargetArn", "") if "RedrivePolicy" in attrs else ""
        )
        if dead_letter:
            out.connections.append(
                Connection(source=attrs["QueueArn"], target=dead_letter, label="failed messages go to")
            )
        out.resources.append(
            ctx.resource(
                id=attrs["QueueArn"],
                type="sqs",
                name=url.rsplit("/", 1)[-1],
                health="ok",
                status=f"{waiting} message{'' if waiting == 1 else 's'} waiting" if waiting else "Empty",
                tags=tags,
                details={
                    "messages_waiting": str(waiting),
                    "messages_in_flight": attrs.get("ApproximateNumberOfMessagesNotVisible", "0"),
                    "fifo": attrs.get("FifoQueue", "false"),
                    "dead_letter_queue": dead_letter,
                },
            )
        )
    return out
