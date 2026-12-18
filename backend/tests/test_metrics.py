"""Metrics against moto's in-memory CloudWatch."""

from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError

from infraglance import collect, config, metrics
from infraglance.collectors import Facts
from infraglance.models import Resource

REGION = "us-east-1"
CFG = config.Config(group_by_tag="Service", accounts=[config.Account(name="dev", regions=[REGION])])
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
GB = 2**30


def database(name="shop", health="ok"):
    return Resource(id=name, type="rds", name=name, account="dev", region=REGION, health=health, status="Available")


def record(ctx, database, metric, readings):
    """readings: {hours before NOW: value}"""
    ctx.client("cloudwatch").put_metric_data(
        Namespace="AWS/RDS",
        MetricData=[
            {
                "MetricName": metric,
                "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": database}],
                "Timestamp": NOW - timedelta(hours=hours),
                "Value": value,
            }
            for hours, value in readings.items()
        ],
    )


def measured(ctx, resource, facts=None, limits=None):
    metrics.collect(ctx, [resource], facts or Facts(), NOW)
    metrics.judge(resource, metrics.limits(limits or {}))
    return {m.key: m for m in resource.metrics}


def test_a_metric_carries_its_latest_its_worst_and_one_point_per_hour(ctx):
    db = database()
    record(ctx, "shop", "CPUUtilization", {23.5: 20, 2.5: 64, 2.2: 40, 0.5: 31})
    record(ctx, "other", "CPUUtilization", {1: 99})  # another database's readings are not this one's

    cpu = measured(ctx, db)["cpu"]
    assert (cpu.label, cpu.unit, cpu.latest, cpu.worst) == ("CPU", "percent", 31, 64)
    assert len(cpu.points) == metrics.HOURS
    assert (cpu.points[0], cpu.points[21], cpu.points[23]) == (20, 64, 31)  # an hour shows its worst reading
    assert cpu.points.count(None) == metrics.HOURS - 3
    assert (cpu.limit, cpu.breached, db.health, db.issue) == (80, False, "ok", None)


def test_cpu_is_the_busiest_minute_not_the_average(ctx):
    db = database()
    record(ctx, "shop", "CPUUtilization", {3.02: 20, 3.01: 90})  # two readings inside the same five minutes

    cpu = measured(ctx, db)["cpu"]
    assert (cpu.worst, cpu.breached) == (90, True)


def test_metrics_without_readings_are_left_out(ctx):
    db = database()
    record(ctx, "shop", "DatabaseConnections", {1: 40})
    assert list(measured(ctx, db)) == ["connections"]  # no replica lag on a primary, say
    assert measured(ctx, database("never-measured")) == {}


def test_going_past_a_limit_degrades_the_resource_and_says_why(ctx):
    db = database()
    record(ctx, "shop", "CPUUtilization", {9: 85.4, 1: 30})
    record(ctx, "shop", "FreeableMemory", {5: 0.6 * GB, 1: 3 * GB})
    record(ctx, "shop", "DatabaseConnections", {1: 444})

    got = measured(ctx, db)
    assert (got["cpu"].breached, got["free_memory"].breached, got["connections"].breached) == (True, True, False)
    assert (got["free_memory"].low_is_bad, got["free_memory"].worst, got["free_memory"].latest) == (
        True,
        0.6 * GB,
        3 * GB,
    )
    assert got["connections"].limit is None  # shown, never judged
    assert db.health == "warn"
    assert db.issue == "CPU peaked at 85% in the last 24 hours · Free memory dropped to 614 MB in the last 24 hours"


def test_free_storage_is_judged_as_a_share_of_the_disk(ctx):
    roomy, tight, unsized = database("roomy"), database("tight"), database("unsized")
    for name, free in (("roomy", 30 * GB), ("tight", 8 * GB), ("unsized", 1 * GB)):
        record(ctx, name, "FreeStorageSpace", {1: free})
    facts = Facts(capacity={("roomy", "free_storage"): 100 * GB, ("tight", "free_storage"): 100 * GB})

    assert measured(ctx, roomy, facts)["free_storage"].breached is False
    storage = measured(ctx, tight, facts)["free_storage"]
    assert (storage.capacity, storage.limit, storage.breached) == (100 * GB, 10 * GB, True)
    assert tight.issue == "Free storage dropped to 8 GB (8% of 100 GB) in the last 24 hours"
    # With no disk size known there is nothing to take a share of: shown, not judged.
    assert (measured(ctx, unsized)["free_storage"].limit, unsized.health) == (None, "ok")


def test_limits_can_be_moved_or_switched_off_in_the_config(ctx):
    record(ctx, "shop", "CPUUtilization", {1: 85})
    assert measured(ctx, database(), limits={"rds.cpu": 90})["cpu"].breached is False
    assert measured(ctx, database(), limits={"rds.cpu": 50})["cpu"].limit == 50
    off = database()
    assert (measured(ctx, off, limits={"rds.cpu": None})["cpu"].limit, off.health) == (None, "ok")

    with pytest.raises(ValueError, match="unknown thresholds: rds.cpus"):
        config.Config(thresholds={"rds.cpus": 90})


def test_a_stopped_resource_is_not_asked_about(ctx):
    db = database(health="off")
    record(ctx, "shop", "CPUUtilization", {20: 99})
    assert measured(ctx, db) == {}
    assert (db.health, db.issue) == ("off", None)


def test_a_snapshot_carries_each_database_s_metrics(ctx):
    ctx.client("rds").create_db_instance(
        DBInstanceIdentifier="shop", DBInstanceClass="db.t3.micro", Engine="postgres", AllocatedStorage=20
    )
    ctx.client("sqs").create_queue(QueueName="jobs")
    at = datetime.now(UTC) - timedelta(hours=1)
    ctx.client("cloudwatch").put_metric_data(
        Namespace="AWS/RDS",
        MetricData=[
            {
                "MetricName": name,
                "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": "shop"}],
                "Timestamp": at,
                "Value": value,
            }
            for name, value in (("CPUUtilization", 91), ("FreeStorageSpace", 15 * GB))
        ],
    )

    by_name = {r.name: r for r in collect.collect_once(CFG).resources}
    shop = {m.key: m for m in by_name["shop"].metrics}
    assert (shop["cpu"].worst, shop["free_storage"].capacity, shop["free_storage"].breached) == (91, 20 * GB, False)
    assert (by_name["shop"].health, by_name["shop"].issue) == ("warn", "CPU peaked at 91% in the last 24 hours")
    assert by_name["jobs"].metrics == []

    quiet = collect.collect_once(CFG.model_copy(update={"metrics": False}))
    assert all(r.metrics == [] and r.health == "ok" for r in quiet.resources)


def test_failing_metrics_are_recorded_and_resources_are_kept(ctx, monkeypatch):
    def denied(*_):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "GetMetricData")

    ctx.client("sqs").create_queue(QueueName="q")
    monkeypatch.setattr(metrics, "collect", denied)
    snapshot = collect.collect_once(CFG)
    assert [r.name for r in snapshot.resources] == ["q"]
    assert len(snapshot.errors) == 1 and f"dev {REGION} metrics: " in snapshot.errors[0]


def put(ctx, namespace, dimensions, metric, readings):
    """readings: {hours before NOW: value}"""
    ctx.client("cloudwatch").put_metric_data(
        Namespace=namespace,
        MetricData=[
            {
                "MetricName": metric,
                "Dimensions": [{"Name": k, "Value": v} for k, v in dimensions.items()],
                "Timestamp": NOW - timedelta(hours=hours),
                "Value": value,
            }
            for hours, value in readings.items()
        ],
    )


def of(type, name, id=None, **details):
    return Resource(
        id=id or name, type=type, name=name, account="dev", region=REGION, health="ok", status="", details=details
    )


def test_a_queue_with_an_old_message_is_degraded_unless_it_is_a_dead_letter_queue(ctx):
    for name in ("jobs", "jobs-dlq"):
        put(ctx, "AWS/SQS", {"QueueName": name}, "ApproximateAgeOfOldestMessage", {3: 5400, 1: 40})
        put(ctx, "AWS/SQS", {"QueueName": name}, "ApproximateNumberOfMessagesVisible", {3: 250, 1: 2})
    jobs, dlq = of("sqs", "jobs"), of("sqs", "jobs-dlq")
    metrics.collect(ctx, [jobs, dlq], Facts(), NOW)
    for queue in (jobs, dlq):
        metrics.judge(queue, metrics.DEFAULT_LIMITS, {("jobs-dlq", "oldest_message")})

    got = {m.key: m for m in jobs.metrics}
    assert (got["waiting"].latest, got["waiting"].worst) == (2, 250)
    assert (got["oldest_message"].worst, got["oldest_message"].breached) == (5400, True)
    assert (jobs.health, jobs.issue) == ("warn", "Oldest message peaked at 1.5 hours in the last 24 hours")
    # What lands in a dead-letter queue waits there for a person: its age is shown and not judged.
    assert ([m.breached for m in dlq.metrics], dlq.health) == ([False, False], "ok")


def test_a_snapshot_does_not_judge_the_age_of_dead_letters(ctx):
    client = ctx.client("sqs")
    dlq = client.create_queue(QueueName="jobs-dlq")["QueueUrl"]
    arn = client.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    policy = f'{{"deadLetterTargetArn": "{arn}", "maxReceiveCount": "3"}}'
    client.create_queue(QueueName="jobs", Attributes={"RedrivePolicy": policy})
    at = datetime.now(UTC) - timedelta(hours=1)
    for name in ("jobs", "jobs-dlq"):
        ctx.client("cloudwatch").put_metric_data(
            Namespace="AWS/SQS",
            MetricData=[
                {
                    "MetricName": "ApproximateAgeOfOldestMessage",
                    "Dimensions": [{"Name": "QueueName", "Value": name}],
                    "Timestamp": at,
                    "Value": 90000,
                }
            ],
        )

    by_name = {r.name: r for r in collect.collect_once(CFG).resources}
    assert (by_name["jobs"].health, by_name["jobs"].issue) == (
        "warn",
        "Oldest message peaked at 1 day in the last 24 hours",
    )
    assert (by_name["jobs-dlq"].health, by_name["jobs-dlq"].metrics[0].limit) == ("ok", None)


def test_a_load_balancer_s_errors_are_a_share_of_its_requests_hour_by_hour(ctx):
    arn = f"arn:aws:elasticloadbalancing:{REGION}:123456789012:loadbalancer/app/web/0123456789abcdef"
    lb = {"LoadBalancer": "app/web/0123456789abcdef"}
    # 20 hours ago: busy and failing. 10 hours ago: too quiet to judge. 2 hours ago: busy and fine.
    put(ctx, "AWS/ApplicationELB", lb, "RequestCount", {20.5: 600, 20.2: 400, 10.5: 9, 2.5: 5000})
    put(ctx, "AWS/ApplicationELB", lb, "HTTPCode_Target_5XX_Count", {20.5: 20, 10.5: 9})
    put(ctx, "AWS/ApplicationELB", lb, "HTTPCode_ELB_5XX_Count", {20.5: 10, 2.5: 5})
    web = of("alb", "web", arn)
    metrics.collect(ctx, [web], Facts(), NOW)
    metrics.judge(web, metrics.DEFAULT_LIMITS)

    got = {m.key: m for m in web.metrics}
    assert (got["requests"].latest, got["requests"].worst) == (1000, 1000)  # 5000 in five minutes
    errors = got["errors"]
    assert (errors.unit, errors.points[3], errors.points[13], errors.points[21]) == ("percent", 3, None, 0.1)
    assert (errors.latest, errors.worst, errors.limit, errors.breached) == (0.1, 3, 1, True)
    assert web.issue == "5xx errors peaked at 3% in the last 24 hours"

    quiet = of("alb", "quiet", arn.replace("web", "quiet"))
    put(ctx, "AWS/ApplicationELB", {"LoadBalancer": "app/quiet/0123456789abcdef"}, "RequestCount", {1: 3})
    metrics.collect(ctx, [quiet], Facts(), NOW)
    assert [m.key for m in quiet.metrics] == ["requests"]  # never busy enough for an error rate


def test_services_and_instances_are_found_by_their_own_names(ctx):
    put(ctx, "AWS/ECS", {"ClusterName": "main", "ServiceName": "api"}, "MemoryUtilization", {1: 140})
    put(ctx, "AWS/ECS", {"ClusterName": "other", "ServiceName": "api"}, "MemoryUtilization", {1: 20})
    put(ctx, "AWS/EC2", {"InstanceId": "i-0abc"}, "NetworkIn", {1: 50 * 2**20})
    api, node = of("ecs", "api", cluster="main"), of("ec2", "node", instance_id="i-0abc")
    metrics.collect(ctx, [api, node], Facts(), NOW)
    for resource in (api, node):
        metrics.judge(resource, metrics.DEFAULT_LIMITS)

    assert [(m.key, m.worst) for m in api.metrics] == [("memory", 140)]  # of what it reserved: may pass 100
    assert [(m.key, m.worst) for m in node.metrics] == [("network_in", 10 * 2**20)]  # per minute
    assert (api.health, node.health) == ("ok", "ok")  # shown, not judged


@pytest.mark.parametrize(
    ("value", "unit", "said"),
    [
        (85.4, "percent", "85%"),
        (0.26, "percent", "0.3%"),
        (0, "percent", "0%"),
        (0.042, "seconds", "42 ms"),
        (45, "seconds", "45 s"),
        (5400, "seconds", "1.5 hours"),
        (3600, "seconds", "1 hour"),
        (172800, "seconds", "2 days"),
        (300 * 2**10, "bytes", "300 KB"),
        (0.6 * GB, "bytes", "614 MB"),
        (2.5 * GB, "bytes", "2.5 GB"),
        (200 * GB, "bytes", "200 GB"),
        (1234567, "count", "1,234,567"),
    ],
)
def test_values_are_said_in_the_unit_a_person_would_use(value, unit, said):
    assert metrics.show(value, unit) == said
